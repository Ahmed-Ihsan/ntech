# NTech Auto-Builder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **Execution for this plan:** each task is delegated to OpenCode (`zai-coding-plan/glm-5.3-flash`) via the opencode-delegate skill; the orchestrator re-runs the gates, reviews the diff and commits. Implementers never commit.

**Goal:** A `ntech build` command that turns Trend Radar data into the NTech Arabic magazine as a static site (live daily issue, section pages, archive with per-issue PDF, RSS), run every 3 hours by GitHub Actions.

**Architecture:** A new Python package `ntech_builder/` at the NTech repo root uses the `trend-radar-main` submodule as a library (fetch, translate, dedup, normalize, topic keywords, trajectory classification) without modifying it. Pure modules (curate, history, issue, render) are tested offline from a JSON fixture; I/O modules (collect, pdf, cli) are thin. Templates are Jinja2 ports of `magazine/index.html`.

**Tech Stack:** Python ≥ 3.11, Jinja2 3.1, PyYAML, zoneinfo (stdlib), pytest, ruff; headless Google Chrome for PDFs; GitHub Actions + Pages.

**Spec:** `docs/superpowers/specs/2026-10-09-ntech-auto-builder-design.md`

**Ranking calibration (found while capturing the fixture):** `trend_radar.normalization` scores are not comparable across sources (YouTube ≈ 96–100 always, GitHub ≈ 54, RSS/Medium constant 50). Task 3 therefore ranks by an *editorial score*: the item's percentile rank within its own source in this batch (0–100, ties share the average rank; a source with a single item gets 100), multiplied by `Config.source_weights.get(source, 1.0)`. Defaults: `{"youtube": 0.7}`. `Story.score` holds this editorial score; `min_score` applies to it.

## Global Constraints

- Do not modify anything under `trend-radar-main/` (submodule) or `magazine/` (reference template).
- Python ≥ 3.11; dependencies limited to: `jinja2`, `pyyaml`, `httpx` (via trend-radar), stdlib. Dev: `pytest`, `ruff`.
- Jinja2 `Environment(autoescape=True)`; never apply `|safe` to source-derived text.
- Only `http://` / `https://` URLs may appear in output; external links carry `rel="noopener"`.
- Untranslated text renders inside an element with `lang="en" dir="ltr"`.
- All user-visible copy is Arabic, exactly as given in this plan or the spec.
- Default timezone `Asia/Riyadh`; `history.json` keeps 7 days; description trimmed to 220 chars on a word boundary.
- Exit codes: 0 success, 1 build aborted (too few items / render failure), 2 invalid config.
- Gates for every task: `.venv/bin/pytest -q` and `.venv/bin/ruff check ntech_builder tests` (run from repo root).

## Review Focus

1. A source returns an item with an empty or `javascript:` URL, or a title containing `<script>` → item dropped (URL) / title shown as text (escape). Test owned by Task 3 and Task 5.
2. Build runs exactly around local midnight with `current.json` dated yesterday → yesterday frozen once, never twice, numbering continues. Test owned by Task 4.
3. A story with fewer than 3 history points → no sparkline rendered, label «جديد» instead of a percentage. Test owned by Task 2 and Task 5.
4. Keyword "ai" inside an unrelated word ("said", "Thailand") → must not be classified as الذكاء الاصطناعي (match whole tokens, not substrings as Trend Radar's `_matches_topic` does). Test owned by Task 3.
5. Render raises halfway → previous `site/` left untouched and no `site.tmp/` left behind. Test owned by Task 5.

---

### Task 0 (orchestrator, not delegated): environment and fixture

- [ ] Create `.venv`, install `pip install -e ./trend-radar-main jinja2 pyyaml pytest ruff`.
- [ ] Capture `tests/fixtures/items.json`: a JSON list of `IntelItem.to_dict()` objects (≈60–120 items across sources) from the running Trend Radar (`trend-radar fetch --json` or `GET /api/fetch`), normalized to a plain list.
- [ ] Commit fixture.

### Task 1: Package scaffold, models and config

**Files:**
- Create: `pyproject.toml`, `ntech.yaml`, `ntech_builder/__init__.py`, `ntech_builder/models.py`, `ntech_builder/config.py`
- Test: `tests/test_models.py`, `tests/test_config.py`, `tests/conftest.py`

**Interfaces:**
- Produces (`models.py`):
  - `SOURCE_NAMES: dict[str, str]` = `{"github": "GitHub", "hackernews": "Hacker News", "reddit": "Reddit", "arxiv": "arXiv", "producthunt": "Product Hunt", "rss": "RSS", "youtube": "YouTube", "devto": "dev.to", "lobsters": "Lobsters", "medium": "Medium", "news": "أخبار"}`
  - `SECTIONS: list[tuple[str, str, str]]` — `(topic, slug, name_ar)` in priority order: `("ai","ai","الذكاء الاصطناعي")`, `("security","security","الأمن الرقمي")`, `("web","web","تطوير الويب")`, `("mobile","mobile","تطبيقات الجوال")`, `("devops","devops","السحابة والبنية التحتية")`, `("data","data","البيانات")`, `("lang","lang","لغات البرمجة")`, plus fallback `(None,"misc","منوعات تقنية")`.
  - `@dataclass Story`: `url: str, title: str, summary: str, source: str` (key), `section: str` (slug), `score: float` (normalized 0–100), `raw_score: int, first_seen: datetime` (aware UTC), `translated: bool, spark: list[int]` (≤20 points, oldest first), `change_pct: float | None, trajectory: str, confidence: float, velocity: float`; property `source_name -> str` from `SOURCE_NAMES`; `to_dict() -> dict` / `Story.from_dict(d) -> Story` (ISO datetimes).
  - `@dataclass Section`: `slug: str, name: str, stories: list[Story]`, `to_dict`/`from_dict`.
  - `@dataclass Issue`: `number: int, date: date` (local), `built_at: datetime, breaking: Story | None, lead: Story | None, seconds: list[Story], latest: list[Story], radar: list[Story], feature: Story | None, most_engaged: list[Story], dev_blogs: list[Story], sections: list[Section]`, `to_dict`/`from_dict`.
- Produces (`config.py`): `@dataclass Config` with fields `title: str, base_url: str, timezone: str, sources: list[str], limit_per_source: int, min_items: int, translate: bool, min_score: float, max_age_hours: int, block_words: list[str], block_domains: list[str]`; `class ConfigError(ValueError)`; `load_config(path: Path) -> Config`.

- [ ] **Step 1: Write failing tests**
  - `test_story_roundtrip`: `Story.from_dict(s.to_dict()) == s` with an aware datetime.
  - `test_issue_roundtrip`: Issue with a lead, one section and `breaking=None` round-trips through `json.dumps`/`json.loads`.
  - `test_source_name`: `Story(..., source="hackernews").source_name == "Hacker News"`; unknown key returns the key itself.
  - `test_load_default_config`: loading the committed `ntech.yaml` gives `timezone == "Asia/Riyadh"`, `min_score == 20`, `max_age_hours == 72`, `min_items == 25`.
  - `test_bad_config_names_key`: YAML with `filters: {min_score: "high"}` raises `ConfigError` whose message contains `filters.min_score`.
  - `test_unknown_timezone`: `site.timezone: Mars/Base` raises `ConfigError` mentioning `site.timezone`.
- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_models.py tests/test_config.py -q` → FAIL (import errors).
- [ ] **Step 3: Implement.** `ntech.yaml` exactly:

```yaml
site:
  title: NTech
  base_url: ""
  timezone: Asia/Riyadh
build:
  sources: [github, hackernews, reddit, arxiv, producthunt, rss, devto, lobsters, medium, youtube]
  limit_per_source: 30
  min_items: 25
  translate: true
filters:
  min_score: 20
  max_age_hours: 72
  blocklist:
    words: []
    domains: []
```

  `pyproject.toml`: project `ntech-builder`, `requires-python = ">=3.11"`, deps `jinja2>=3.1`, `pyyaml>=6.0`; optional `dev = ["pytest>=7", "ruff"]`; script `ntech = "ntech_builder.cli:main"`; ruff `line-length = 100`; setuptools `packages = ["ntech_builder"]`, package-data for `templates/**` and `static/**` (directories added in Task 5 under `ntech_builder/`). Validate timezone with `zoneinfo.ZoneInfo`.
- [ ] **Step 4:** Gates pass.
- [ ] **Step 5:** Orchestrator commits `feat: scaffold ntech_builder models and config`.

### Task 2: History and momentum

**Files:** Create `ntech_builder/history.py`; Test `tests/test_history.py`

**Interfaces:**
- Consumes: `trend_radar.momentum.classify_trajectory(velocity: float, acceleration: float, score: int) -> str`.
- Produces:
  - `History` class: `History.load(path: Path) -> History` (missing file → empty), `save(path: Path) -> None` (UTF-8, sorted keys), `record(url: str, score: int, at: datetime) -> None`, `first_seen(url: str) -> datetime | None`, `points(url: str) -> list[tuple[datetime, int]]` (oldest first), `prune(now: datetime, days: int = 7) -> None` (drops points older than `days`, and URLs left empty).
  - `momentum(points: list[tuple[datetime, int]]) -> Momentum` where `@dataclass Momentum: spark: list[int], change_pct: float | None, velocity: float, acceleration: float, trajectory: str, confidence: float`.
- File format `data/history.json`: `{"<url>": [["<iso>", <score>], ...]}`.

- [ ] **Step 1: Failing tests**
  - `test_record_and_first_seen`: two records 3h apart → `first_seen` is the earlier one; `points` has 2 entries oldest first.
  - `test_record_same_timestamp_not_duplicated`: recording the same `(url, at)` twice keeps one point.
  - `test_prune_drops_old`: point 8 days old removed, 6 days old kept; URL with only old points removed entirely.
  - `test_roundtrip_file(tmp_path)`: save → load gives equal `points`.
  - `test_momentum_rising`: scores `[100,120,150,200]` hourly → `change_pct == 100.0`, `velocity > 0`, `spark == [100,120,150,200]`.
  - `test_momentum_too_few_points`: 2 points → `spark == []`, `change_pct is None`, `trajectory == "new"`, `confidence == 0.0`.
  - `test_spark_capped_at_20`: 30 points → `len(spark) == 20` and it holds the latest 20.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3: Implement.** velocity = (last − previous score) / hours between them; acceleration = velocity_last − velocity_prev divided by hours; `change_pct = round((last − first) / first * 100, 1)` over the spark window (None if first == 0); `confidence = min(1.0, len(points) / 8)`; trajectory from `classify_trajectory(...)` when ≥ 3 points, else `"new"`.
- [ ] **Step 4:** Gates pass. **Step 5:** Commit `feat: score history and momentum`.

### Task 3: Curation (filters, dedup, normalize, sections)

**Files:** Create `ntech_builder/curate.py`; Test `tests/test_curate.py`

**Interfaces:**
- Consumes: `IntelItem` (`trend_radar.models`), `DedupEngine().deduplicate(items) -> (unique, groups)` (`trend_radar.dedup`), `enrich_with_normalized(items)` (`trend_radar.normalization`, sets `item.extra["normalized_score"]`), `TrendRadar.TOPIC_KEYWORDS` (`trend_radar.core`), `Config`, `SECTIONS`, `History.first_seen`.
- Produces:
  - `clean_summary(text: str, limit: int = 220) -> str` — strip HTML tags and collapse whitespace, cut on a word boundary, append `…` only when cut.
  - `is_arabic(text: str) -> bool` — more than half of letters in U+0600–U+06FF.
  - `assign_section(item: IntelItem) -> str` — slug; tokens = `re.findall(r"[a-z0-9+#.-]+", (title + description + tags).lower())`, a keyword matches only as a whole token; section with most matches wins, ties by `SECTIONS` order; none → `"misc"`. Uses `item.extra["original_title"]`/`["original_description"]` when present (translated items).
  - `curate(items: list[IntelItem], cfg: Config, history: History, now: datetime) -> tuple[list[IntelItem], dict[str, int]]` — returns kept items sorted by normalized score desc, and a counter of drops per reason with keys `"bad_url"`, `"blocked"`, `"low_score"`, `"too_old"`, `"duplicate"`. Item age = `now − (history.first_seen(url) or now)`.

- [ ] **Step 1: Failing tests** (items built with a small `make_item(**kw)` helper in `conftest.py`)
  - `test_drops_non_http_urls`: `""`, `"javascript:alert(1)"`, `"ftp://x"` dropped, counted under `bad_url`.
  - `test_blocklist_word_and_domain`: word in description (case-insensitive) and `domains: ["spam.example"]` matching `https://sub.spam.example/a` both dropped as `blocked`.
  - `test_min_score_and_age`: normalized score below 20 → `low_score`; `first_seen` 73h ago → `too_old`.
  - `test_ai_token_not_substring`: title `"Thailand said hello"` → `"misc"`; title `"New LLM agent framework"` → `"ai"`.
  - `test_section_tie_uses_priority`: one ai keyword and one security keyword → `"ai"`.
  - `test_clean_summary`: `"<p>Hello <b>world</b></p>"` → `"Hello world"`; 300-char text → ≤ 221 chars ending with `…`, not mid-word.
  - `test_is_arabic`: `"مرحبا بالعالم"` True; `"Hello GitHub"` False.
  - `test_fixture_curates(fixture_items)`: the real fixture yields ≥ 25 kept items, all with http(s) URLs.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Gates pass. **Step 5:** Commit `feat: curate items into sections`.

### Task 4: Issue assembly and daily freezing

**Files:** Create `ntech_builder/issue.py`; Test `tests/test_issue.py`

**Interfaces:**
- Consumes: Task 1 models, Task 2 `History`/`momentum`, Task 3 `assign_section`, `is_arabic`, `clean_summary`.
- Produces:
  - `to_story(item: IntelItem, history: History) -> Story` — `translated = is_arabic(item.title)`; summary via `clean_summary(item.description)`; momentum fields from `momentum(history.points(item.url))`; `first_seen` from history (fallback `item.fetched_at`).
  - `assemble(items: list[IntelItem], history: History, number: int, today: date, now: datetime) -> Issue` — slot rules (each story used in at most one of breaking/lead/seconds/feature/most_engaged/dev_blogs; `latest`, `radar` and `sections` may repeat):
    - breaking: first with `trajectory == "viral"`, `confidence >= 0.6` and `change_pct >= 50` (relative growth, because `classify_trajectory` uses absolute thresholds that YouTube view counts always exceed), else None.
    - lead: highest score with `translated` and non-empty summary; None if none.
    - seconds: next 3 by score, each from a different section than each other and than the lead.
    - latest: 5 most recent `first_seen`.
    - radar: top 5 by `change_pct` among stories with `len(spark) >= 3` and `change_pct is not None`; fill with highest score if fewer.
    - feature: highest-scored `arxiv` or `github` story with summary ≥ 120 chars.
    - most_engaged: next 5 by score.
    - dev_blogs: top 4 from `devto`, `medium`, `lobsters`.
    - sections: in `SECTIONS` order, only non-empty, stories sorted by score.
  - `Archive` helpers: `issue_number(issues_dir: Path) -> int` (= count of `*.json` + 1); `freeze_if_needed(data_dir: Path, today: date) -> Issue | None` — if `data/current.json` exists and its `date < today` and `data/issues/<date>.json` does not exist, move it there and return the frozen Issue; otherwise None. `save_current(data_dir: Path, issue: Issue) -> None`; `load_archive(issues_dir: Path) -> list[Issue]` newest first.

- [ ] **Step 1: Failing tests**
  - `test_slots_unique`: on the fixture, no URL appears in two of breaking/lead/seconds/feature/most_engaged/dev_blogs.
  - `test_lead_requires_translation`: untranslated top item is skipped for lead; lead is the best Arabic-titled item.
  - `test_seconds_distinct_sections`: three seconds have three distinct sections, none equal to lead's.
  - `test_no_breaking_without_viral`: no viral story → `breaking is None`.
  - `test_freeze_once(tmp_path)`: current dated 2026-10-08, today 2026-10-09 → frozen returned and file `issues/2026-10-08.json` written; calling again returns None and does not overwrite.
  - `test_no_freeze_same_day(tmp_path)`: current dated today → None.
  - `test_numbering(tmp_path)`: two archived JSONs → `issue_number == 3`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Gates pass. **Step 5:** Commit `feat: assemble daily issue and archive`.

### Task 5: Templates, static assets, renderer and RSS

**Files:**
- Create: `ntech_builder/templates/{base,index,section,issue,archive}.html`, `ntech_builder/templates/partials/{masthead,story_card,radar_table,footer}.html`, `ntech_builder/static/{styles.css,print.css,app.js}` (copied from `magazine/assets/`, then edited), `ntech_builder/render.py`, `ntech_builder/feed.py`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `Issue`, `Section`, `Story`, `Config`.
- Produces:
  - `render_site(out_dir: Path, current: Issue, archive: list[Issue], cfg: Config, pdfs: dict[date, str]) -> None` — atomic: write into `out_dir.with_name(out_dir.name + ".tmp")`, then replace `out_dir`; on any exception delete the tmp dir and re-raise. Writes `index.html`, `sections/<slug>.html` per non-empty section, `issues/<YYYY-MM-DD>/index.html` per archived issue, `archive.html`, `feed.xml`, `static/*`.
  - `build_feed(issue: Issue, cfg: Config) -> str` — RSS 2.0, one `<item>` per story in `issue.sections`, link = story URL.

Template rules (port of `magazine/index.html`; keep its classes so the CSS applies):
- Masthead edition text: `العدد {{ number }}` and the Arabic long date (`9 أكتوبر 2026` format; month names: يناير فبراير مارس أبريل مايو يونيو يوليو أغسطس سبتمبر أكتوبر نوفمبر ديسمبر; weekday: الأحد الاثنين الثلاثاء الأربعاء الخميس الجمعة السبت).
- Nav built from non-empty sections, linking `sections/<slug>.html`; current page gets `aria-current="page"`. Utility bar links: «الأرشيف» → `archive.html`, «RSS» → `feed.xml`.
- Story card: title links to `story.url` with `rel="noopener"`; meta shows `.cat` linking to the section page and `عبر {{ story.source_name }}`; untranslated title wrapped in `<span lang="en" dir="ltr">`. Momentum span `<span class="mo up|down" data-spark="...">` with `صاعد N%` / `هابط N%`; when `spark` is empty render `<span class="mo">جديد</span>` with no `data-spark`.
- Lead: `.lead-momentum` block only when `len(lead.spark) >= 3`, caption «تطور الاهتمام بالموضوع خلال آخر {{ hours }} ساعة».
- Sections renamed per spec: «الأكثر تفاعلاً», «من مدونات المطورين», «رادار اليوم»; radar note: «تُجمع البيانات من مصادر المطورين عبر Trend Radar، وتُحدَّث كل 3 ساعات.»
- Remove podcast, newsletter form, opinion avatars; replace with a panel «تابع NTech» containing the RSS link.
- Archived issue page: same layout, the PDF button becomes `<a class="btn btn-primary" href="ntech-YYYY-MM-DD.pdf" download>تحميل العدد PDF</a>` when `pdfs` has that date, else the print button.
- Base path: all links relative so the site works under a GitHub Pages sub-path.

- [ ] **Step 1: Failing tests** (render the fixture issue into `tmp_path`)
  - `test_writes_pages`: `index.html`, `archive.html`, `feed.xml` exist, and one `sections/<slug>.html` per non-empty section.
  - `test_external_links_from_items`: every `href` starting with `http` in `index.html` is a story URL from the issue and its `<a>` has `rel="noopener"`.
  - `test_escapes_titles`: a story titled `<script>alert(1)</script>` appears as `&lt;script&gt;` and no `<script>alert` substring exists.
  - `test_untranslated_marked_ltr`: an English-titled story renders inside `lang="en" dir="ltr"`.
  - `test_new_story_label`: a story with empty spark renders `جديد` and no `data-spark` for that card.
  - `test_atomic_on_failure`: pre-create `out_dir/index.html` with `OLD`; monkeypatch the template loader to raise mid-render → `index.html` still `OLD` and no `.tmp` dir remains.
  - `test_feed_valid_xml`: `xml.etree.ElementTree.fromstring(build_feed(...))` succeeds and item count equals stories in sections.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Gates pass; also open `site/index.html` from an offline build in a browser for a visual check (orchestrator). **Step 5:** Commit `feat: render static site from issue`.

### Task 6: Collect, PDF and CLI pipeline

**Files:** Create `ntech_builder/collect.py`, `ntech_builder/pdf.py`, `ntech_builder/cli.py`; Test `tests/test_cli.py`

**Interfaces:**
- Consumes: everything above; `TrendRadar(use_cache=True).collect(sources=..., limit=..., save=False, translate=False) -> TrendSnapshot` (note: `fetch_all` used in trend-radar's CLI does not exist) (`.items`, `.errors`); `Translator(target="ar", cache_path=data_dir / "translations_ar.json").translate_items(items)`.
- Produces:
  - `collect(cfg: Config) -> tuple[list[IntelItem], list[str]]` (items, error strings).
  - `load_offline(path: Path) -> list[IntelItem]` via `IntelItem.from_dict`.
  - `make_pdf(html_path: Path, pdf_path: Path) -> bool` — find `google-chrome`/`google-chrome-stable`/`chromium` with `shutil.which`; run `--headless=new --disable-gpu --no-sandbox --no-pdf-header-footer --virtual-time-budget=5000 --print-to-pdf=<pdf> file://<html>` with a 120 s timeout; return False (and log a warning) if no browser or non-zero exit.
  - `main(argv: list[str] | None = None) -> int` — argparse subcommands:
    - `build [--config ntech.yaml] [--data data] [--out site] [--offline FILE] [--now ISO]`: load config (ConfigError → print message, return 2) → items (collect or offline; offline skips translation) → record every item's score in history at `now` → `curate` → if kept < `min_items`: print `«عدد العناصر بعد الفلترة (N) أقل من الحد الأدنى (M). أُبقي الموقع السابق.»`, return 1 → freeze_if_needed → assemble current issue → render_site → for each archived issue without a PDF in `out/issues/<date>/`, `make_pdf` → save history (pruned), current.json, translations → print summary (items per source, drops per reason, stories per section, duration) → return 0. Render exception → print error, return 1, data files not written.
    - `serve [--out site] [--port 8000]`: `http.server` on the output dir.

- [ ] **Step 1: Failing tests**
  - `test_offline_build(tmp_path)`: `main(["build","--offline","tests/fixtures/items.json","--now","2026-10-09T12:00:00+03:00","--data",d,"--out",o])` returns 0; `o/index.html` exists; `d/history.json` and `d/current.json` written.
  - `test_too_few_items_keeps_site(tmp_path)`: fixture with 5 items, pre-existing `o/index.html` = `OLD` → returns 1, file unchanged, `d/current.json` not created.
  - `test_bad_config_exit_2(tmp_path)`: invalid yaml → returns 2.
  - `test_midnight_freeze(tmp_path)`: build at `2026-10-09T23:30+03:00` then at `2026-10-10T00:30+03:00` → `d/issues/2026-10-09.json` exists, `o/issues/2026-10-09/index.html` exists, second `index.html` shows `العدد 2`. (Monkeypatch `make_pdf` to return False.)
  - `test_pdf_missing_browser(monkeypatch)`: `shutil.which` → None ⇒ `make_pdf` returns False without raising.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Gates pass; orchestrator runs one real `ntech build` with network and inspects `site/`. **Step 5:** Commit `feat: ntech build pipeline and CLI`.

### Task 7: Scheduled build and deploy

**Files:** Create `.github/workflows/build.yml`, `README.md`

- [ ] **Step 1:** Workflow: triggers `schedule: - cron: "0 */3 * * *"` and `workflow_dispatch`; permissions `contents: write, pages: write, id-token: write`; `concurrency: ntech-build`; steps: checkout with `submodules: recursive`, setup-python 3.11, `pip install -e ./trend-radar-main -e .`, `ntech build` (env `GITHUB_TOKEN` passed for GitHub source rate limits), commit `data/` if changed (`data: build <UTC timestamp>`) and push, `actions/upload-pages-artifact` with `path: site`, `actions/deploy-pages`. If `ntech build` exits 1 the job stops before deploy (previous Pages deploy stays live).
- [ ] **Step 2:** README (Arabic) sections: ما هو، التشغيل المحلي (`python -m venv .venv`, install, `ntech build`, `ntech serve`), الإعدادات (`ntech.yaml` keys), النشر على GitHub Pages (create repo, push, Settings → Pages → Source: GitHub Actions), الأرشيف وPDF.
- [ ] **Step 3:** Verify: `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/build.yml'))"` succeeds; gates pass.
- [ ] **Step 4:** Commit `ci: scheduled build and GitHub Pages deploy`.
