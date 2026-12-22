"""Command-line interface: build the magazine or serve it locally."""

import argparse
import shutil
import sys
import time
from collections import Counter
from datetime import UTC, date, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

from trend_radar.models import SourceType
from trend_radar.translate import Translator

from ntech_builder.ai import (
    filter_selection,
    judge_rest,
    load_decisions,
    run_jev,
    save_decisions,
    without_rejected,
)
from ntech_builder.collect import collect, load_offline
from ntech_builder.config import Config, ConfigError, load_config
from ntech_builder.curate import curate, fresh_videos, select
from ntech_builder.history import History
from ntech_builder.issue import (
    assemble,
    freeze_if_needed,
    issue_number,
    load_archive,
    save_current,
    to_story,
)
from ntech_builder.labs import entries_from_items, load_labs, merge, save_labs
from ntech_builder.models import Issue
from ntech_builder.pdf import make_pdf
from ntech_builder.previews import enrich
from ntech_builder.render import render_site

TRANSLATIONS_CACHE = "translations_ar.json"
AI_DECISIONS = "ai_decisions.json"
PREVIEWS_CACHE = "previews.json"
LABS_STORE = "labs.json"


def _stored_pdfs(pdf_dir: Path, archive: list[Issue]) -> dict[date, str]:
    """Map archived issue dates to PDFs already generated under data/pdfs."""
    pdfs: dict[date, str] = {}
    for issue in archive:
        name = f"ntech-{issue.date.isoformat()}.pdf"
        if (pdf_dir / name).exists():
            pdfs[issue.date] = name
    return pdfs


def _copy_pdfs(pdf_dir: Path, out: Path, archive: list[Issue]) -> None:
    """Each render replaces the whole out dir, so stored PDFs must be copied back in."""
    for issue in archive:
        name = f"ntech-{issue.date.isoformat()}.pdf"
        stored = pdf_dir / name
        if not stored.exists():
            continue
        destination = out / "issues" / issue.date.isoformat() / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(stored, destination)


def _parse_now(raw: str | None) -> datetime | None:
    if raw is None:
        return datetime.now(UTC)
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


# Titles from these sources are names (a repository, a product), not sentences;
# machine translation mangles them, so only their descriptions are translated.
NAME_TITLE_SOURCES = frozenset({SourceType.GITHUB, SourceType.PRODUCTHUNT})


def restore_name_titles(items: list) -> None:
    for item in items:
        if item.source not in NAME_TITLE_SOURCES:
            continue
        original = str(item.extra.get("original_title") or item.title)
        item.title = original
        item.extra["original_title"] = original


def _translate(items: list, translator: Translator) -> list:
    # Native Arabic feed items are already in the magazine language.
    native_arabic = [item for item in items if item.extra.get("lang") == "ar"]
    translatable = [item for item in items if item.extra.get("lang") != "ar"]
    items = translator.translate_items(translatable) + native_arabic
    restore_name_titles(items)
    return items


def _add_previews(
    items: list, cache_path: Path, history: History, translator: Translator | None
) -> int:
    gained = enrich(items, cache_path, keep=history.first_seen)
    if translator:
        for item in items:
            if item.extra.get("preview_summary") and item.extra.get("lang") != "ar":
                item.description = translator.translate(item.description)
    return gained


def _select_with_ai(
    curated: list, cfg: Config, history: History, path: Path
) -> tuple[list, list, list]:
    """The issue's items, the ones the model turned down, and every item it has not."""
    decisions = load_decisions(path)
    model_works = True

    def judge(records: list[dict]) -> dict:
        nonlocal model_works
        verdicts = run_jev(records, cfg)
        model_works = bool(verdicts)
        decisions.update(verdicts)
        # Saved per batch: judging takes minutes, so an interrupted build keeps its work.
        # History drops old URLs, which keeps the verdict file from growing forever.
        save_decisions(path, {url: v for url, v in decisions.items() if history.first_seen(url)})
        return verdicts

    kept, rejected = filter_selection(curated, cfg, decisions, judge)
    if len(kept) < cfg.min_items:
        unfiltered = select(curated, cfg)
        if len(unfiltered) >= cfg.min_items:
            print(
                f"الفرز بالذكاء الاصطناعي أبقى {len(kept)} فقط؛ تجاهل الفرز في هذا البناء.",
                file=sys.stderr,
            )
            return unfiltered, [], curated
    if model_works:
        judge_rest(curated, decisions, judge)
    return kept, rejected, without_rejected(curated, cfg, decisions)


def _render_or_abort(
    out: Path, current: Issue, archive: list[Issue], cfg, pdfs, labs: list, pool: list
) -> bool:
    try:
        render_site(out, current, archive, cfg, pdfs, labs=labs, pool=pool)
    except Exception as exc:  # noqa: BLE001 — template/IO errors are arbitrary; report and keep the old site
        print(f"تعذّر توليد الموقع: {exc}", file=sys.stderr)
        return False
    return True


def _build(args: argparse.Namespace) -> int:
    started = time.monotonic()
    try:
        cfg = load_config(Path(args.config))
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 2

    now = _parse_now(args.now)
    if now is None:
        print(
            "--now يحتاج تاريخًا ووقتًا مع المنطقة الزمنية، مثل 2026-10-09T12:00:00+03:00",
            file=sys.stderr,
        )
        return 2

    data_dir = Path(args.data)
    out = Path(args.out)
    today = now.astimezone(ZoneInfo(cfg.timezone)).date()

    translator = None
    lab_items: list = []
    if args.offline:
        items = load_offline(Path(args.offline))
    else:
        items, errors, lab_items = collect(cfg)
        for error in errors:
            print(error, file=sys.stderr)
        if cfg.translate:
            data_dir.mkdir(parents=True, exist_ok=True)
            translator = Translator(target="ar", cache_path=data_dir / TRANSLATIONS_CACHE)
            # The issue goes first: it matters more if the translator starts refusing.
            items = _translate(items, translator)
            lab_items = _translate(lab_items, translator)

    fresh_labs, undated = entries_from_items(lab_items, cfg)
    lab_entries = merge(load_labs(data_dir / LABS_STORE), fresh_labs, cfg, now)
    # Saved at once, so a build that aborts later loses no post. An offline build only
    # reads the store: its chosen --now must not rewrite real publish dates.
    if not args.offline:
        save_labs(data_dir / LABS_STORE, lab_entries)

    history = History.load(data_dir / "history.json")
    for item in items:
        history.record(item.url, item.score, now)

    curated, drops = curate(items, cfg, history, now)
    if cfg.ai_enabled and not args.offline:
        kept, rejected, candidates = _select_with_ai(
            curated, cfg, history, data_dir / AI_DECISIONS
        )
    else:
        kept, rejected, candidates = select(curated, cfg), [], curated
    drops["over_cap"] = len(curated) - len(kept) - len(rejected)
    if len(kept) < cfg.min_items:
        print(
            f"عدد العناصر بعد الفلترة ({len(kept)}) أقل من الحد الأدنى ({cfg.min_items})."
            " أُبقي الموقع السابق.",
            file=sys.stderr,
        )
        return 1

    previewed = 0
    if cfg.previews and not args.offline:
        previewed = _add_previews(kept, data_dir / PREVIEWS_CACHE, history, translator)

    freeze_if_needed(data_dir, today)
    current = assemble(
        kept,
        history,
        issue_number(data_dir / "issues"),
        today,
        now,
        videos=fresh_videos(items, cfg, now),
    )
    archive = load_archive(data_dir / "issues")
    # Converted after the previews, which fill in the selected items in place.
    pool = [to_story(item, history) for item in candidates]

    pdf_dir = data_dir / "pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    pdfs = _stored_pdfs(pdf_dir, archive)
    if not _render_or_abort(out, current, archive, cfg, pdfs, lab_entries, pool):
        return 1
    _copy_pdfs(pdf_dir, out, archive)

    produced = False
    for issue in archive:
        stored = pdf_dir / f"ntech-{issue.date.isoformat()}.pdf"
        if stored.exists():
            continue
        issue_dir = out / "issues" / issue.date.isoformat()
        if make_pdf(issue_dir / "print.html", stored):
            pdfs[issue.date] = stored.name
            produced = True
    if produced:
        if not _render_or_abort(out, current, archive, cfg, pdfs, lab_entries, pool):
            return 1
        _copy_pdfs(pdf_dir, out, archive)

    history.prune(now)
    data_dir.mkdir(parents=True, exist_ok=True)
    history.save(data_dir / "history.json")
    save_current(data_dir, current)

    duration = time.monotonic() - started
    per_source = Counter(item.source.value for item in items)
    print(f"العدد {current.number} — {today.isoformat()}")
    print(
        f"العناصر ({len(items)}): "
        + ", ".join(f"{name}: {count}" for name, count in sorted(per_source.items()))
    )
    print("المحذوف: " + ", ".join(f"{reason}: {count}" for reason, count in drops.items()))
    if previewed:
        print(f"أُكملت صورة أو ملخص من صفحة المصدر: {previewed}")
    if rejected:
        print(f"استبعد الذكاء الاصطناعي: {len(rejected)}")
        for item in rejected:
            print(f"  - {item.extra.get('original_title') or item.title}")
    chosen = {item.url for item in [*candidates, *rejected]}
    left_out = [item for item in curated if item.url not in chosen]
    if left_out:
        print(f"استُبعد من «خلاصتي»: {len(left_out)}")
        for item in left_out:
            print(f"  - {item.extra.get('original_title') or item.title}")
    if lab_entries:
        print(f"المختبرات: {len(lab_entries)} منشورًا")
    if undated:
        print(f"تُخطّي من منشورات المختبرات بلا تاريخ نشر: {undated}")
    print("الأقسام: " + ", ".join(f"{s.name}: {len(s.stories)}" for s in current.sections))
    print(f"المدة: {duration:.1f} ثانية")
    return 0


class _SiteHandler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        # Without it a browser guesses how long to keep a page, and shows an old
        # build after a new one.
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def site_server(out: Path, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), partial(_SiteHandler, directory=str(out)))


def _serve(args: argparse.Namespace) -> int:
    server = site_server(Path(args.out), args.port)
    print(f"عرض الموقع على http://localhost:{args.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ntech", description="بناء مجلة NTech التقنية")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="اجمع العناصر وابنِ الموقع")
    build.add_argument("--config", default="ntech.yaml")
    build.add_argument("--data", default="data")
    build.add_argument("--out", default="site")
    build.add_argument("--offline", metavar="FILE", help="ملف JSON بدل الجلب من الشبكة")
    build.add_argument("--now", metavar="ISO", help="وقت البناء بصيغة ISO مع المنطقة الزمنية")
    build.set_defaults(func=_build)

    serve = sub.add_parser("serve", help="اعرض الموقع محليًا")
    serve.add_argument("--out", default="site")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
