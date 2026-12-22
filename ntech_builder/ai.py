"""Drop non-tech and promotional stories using verdicts from a local decision model."""

import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from trend_radar.models import IntelItem, SourceType

from ntech_builder.config import Config
from ntech_builder.curate import clean_summary, select

WORKER = Path(__file__).with_name("jev_worker.py")
TIMEOUT_BASE_SECONDS = 60
TIMEOUT_PER_ITEM_SECONDS = 20
# Verdicts are saved after each batch, so an interrupted build loses at most this many.
JUDGE_BATCH = 40
# Huge integers and deeply nested JSON raise outside ValueError.
_UNREADABLE = (KeyError, TypeError, ValueError, OverflowError, RecursionError)


@dataclass(frozen=True)
class Verdict:
    """Probabilities rather than a decision, so thresholds can change without re-judging."""

    tech: float
    promo: float


Judge = Callable[[list[dict]], dict[str, Verdict]]


def _warn(message: str) -> None:
    print(message, file=sys.stderr)


def _verdict(entry: object) -> Verdict | None:
    try:
        verdict = Verdict(float(entry["tech"]), float(entry["promo"]))
    except _UNREADABLE:
        return None
    # Written as chained comparisons so that NaN is refused too.
    if 0 <= verdict.tech <= 1 and 0 <= verdict.promo <= 1:
        return verdict
    return None


def load_decisions(path: Path) -> dict[str, Verdict]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as exc:
        _warn(f"تعذّر قراءة {path}: {exc}")
        return {}
    if not isinstance(raw, dict):
        return {}
    parsed = {url: _verdict(entry) for url, entry in raw.items()}
    return {url: verdict for url, verdict in parsed.items() if verdict}


def save_decisions(path: Path, decisions: dict[str, Verdict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {url: asdict(verdict) for url, verdict in sorted(decisions.items())}
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def _parse_output(output: str, requested: set[str]) -> dict[str, Verdict]:
    verdicts: dict[str, Verdict] = {}
    for line in output.splitlines():
        try:
            entry = json.loads(line)
            url = entry["url"]
        except _UNREADABLE:
            continue
        verdict = _verdict(entry)
        if verdict and isinstance(url, str) and url in requested:
            verdicts[url] = verdict
    return verdicts


def run_jev(records: list[dict], cfg: Config) -> dict[str, Verdict]:
    """Verdicts for whatever the worker managed to score; never raises for a broken model."""
    if not records:
        return {}
    command = [cfg.ai_python, str(WORKER), str(Path(cfg.ai_jev_dir).expanduser())]
    timeout = TIMEOUT_BASE_SECONDS + TIMEOUT_PER_ITEM_SECONDS * len(records)
    problem = ""
    try:
        done = subprocess.run(
            command,
            input=json.dumps(records).encode(),
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        output = done.stdout
        if done.returncode != 0:
            errors = done.stderr.decode(errors="replace").strip().splitlines()
            problem = errors[-1] if errors else f"exit code {done.returncode}"
    except subprocess.TimeoutExpired as exc:
        output, problem = exc.stdout or b"", f"تجاوز المهلة ({timeout} ثانية)"
    except OSError as exc:
        output, problem = b"", str(exc)
    if problem:
        _warn(f"تعذّر إكمال الفرز بالذكاء الاصطناعي: {problem}")
    requested = {record["url"] for record in records}
    verdicts = _parse_output(output.decode(errors="replace"), requested)
    missing = len(requested) - len(verdicts)
    if missing and not problem:
        _warn(f"لم يُحكم على {missing} من {len(requested)} خبرًا بالذكاء الاصطناعي")
    return verdicts


def _judgeable(item: IntelItem) -> bool:
    # The model's accuracy was only measured on English text.
    return item.extra.get("lang") != "ar"


def _record(item: IntelItem) -> dict:
    description = item.extra.get("original_description") or item.description
    return {
        "url": item.url,
        "title": str(item.extra.get("original_title") or item.title),
        "summary": clean_summary(str(description)),
        "source": item.source.value,
    }


def _turned_down(item: IntelItem, verdict: Verdict | None, cfg: Config) -> bool:
    if verdict is None:
        return False
    if verdict.tech < cfg.ai_min_tech:
        return True
    # A repository describes itself, which the model reads as promotion.
    return item.source is not SourceType.GITHUB and verdict.promo >= cfg.ai_max_promo


def judge_rest(items: list[IntelItem], decisions: dict[str, Verdict], judge: Judge) -> None:
    """Judge the items the selection never reached, adding their verdicts to ``decisions``."""
    pending = [item for item in items if _judgeable(item) and item.url not in decisions]
    for start in range(0, len(pending), JUDGE_BATCH):
        verdicts = judge([_record(item) for item in pending[start : start + JUDGE_BATCH]])
        # A broken model would spend its whole timeout again on every batch.
        if not verdicts:
            return
        decisions.update(verdicts)


def without_rejected(
    items: list[IntelItem], cfg: Config, decisions: dict[str, Verdict]
) -> list[IntelItem]:
    """The items no stored verdict turns down; the ones never judged stay."""
    return [
        item
        for item in items
        if not (_judgeable(item) and _turned_down(item, decisions.get(item.url), cfg))
    ]


def filter_selection(
    candidates: list[IntelItem],
    cfg: Config,
    decisions: dict[str, Verdict],
    judge: Judge,
) -> tuple[list[IntelItem], list[IntelItem]]:
    """Select the issue, judging only what gets picked, until no pick is turned down.

    New verdicts are added to ``decisions``. Returns the picked and the rejected items.
    """
    pool = list(candidates)
    rejected: list[IntelItem] = []
    asked: set[str] = set()
    judge_works = True
    while True:
        picked = select(pool, cfg)
        pending = [
            item
            for item in picked
            if _judgeable(item) and item.url not in decisions and item.url not in asked
        ]
        if pending and judge_works:
            asked.update(item.url for item in pending)
            verdicts = judge([_record(item) for item in pending])
            decisions.update(verdicts)
            # Calling a broken model again for every replacement would multiply its timeout.
            judge_works = bool(verdicts)
        turned_down = [
            item
            for item in picked
            if _judgeable(item) and _turned_down(item, decisions.get(item.url), cfg)
        ]
        if not turned_down:
            return picked, rejected
        rejected.extend(turned_down)
        gone = {id(item) for item in turned_down}
        pool = [item for item in pool if id(item) not in gone]
