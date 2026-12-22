# AI Labs Section Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `labs.html` page that shows what AI companies announced themselves in the last 30 days.

**Architecture:** Lab feeds move to a `labs:` config block and are downloaded once; the daily issue takes its usual slice, and `labs.py` keeps the 30-day set in `data/labs.json`. `render.py` draws the page, the nav tab and a front-page strip; `app.js` adds filtering, search and new-marks on top of a page that is complete without it.

**Tech Stack:** Python ≥ 3.11, jinja2, pyyaml, stdlib, `trend_radar`; plain CSS and JavaScript.

**Spec:** `docs/superpowers/specs/2026-12-22-ntech-labs-section-design.md`

## Global Constraints

- Never modify `trend-radar-main/` or `magazine/`. Add no dependencies.
- Tests never touch the network. Jinja2 autoescape stays on; source-derived text is never `|safe`.
- Comments explain why, never reference tasks or plans.
- No `git add` / `git commit` by implementers; the reviewer commits after each task.
- Gates after every task, from the repo root: `.venv/bin/pytest -q` and `.venv/bin/ruff check ntech_builder tests`, both clean.
- Page title «المختبرات», second nav tab after «الرئيسية»; strip title «من المختبرات», 5 entries.
- Kinds: `news` «أخبار», `research` «أبحاث», `engineering` «هندسة».
- Nothing in this section aborts a build; an invalid `labs` config exits with code 2.

## Review Focus

- The same post arrives from two feeds (OpenAI blog and research): one entry, carrying the more specific kind. (Task 2)
- A feed dates a post in the future: it is stored as published now, not pinned above everything. (Task 2)
- `data/labs.json` is corrupt, or one record lacks a key: the build continues with what can be read. (Task 2)
- First build with RSSHub down: the page shows the companies that answered and lists no empty ones. (Task 4)
- A post at 22:00 UTC belongs to the next day in Asia/Riyadh: day headings follow the site's timezone. (Task 4)

---

### Task 1: `labs` configuration

**Files:**
- Modify: `ntech_builder/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces: `LabFeed(Feed)` with `kind: str = "news"`; `Company(name: str, slug: str, feeds: list[LabFeed])`; `Config.labs: list[Company]`; `Config.labs_window_days: int = 30`.

- [ ] **Step 1: Write the failing tests**

```python
def test_default_labs_companies():
    cfg = Config()
    assert cfg.labs_window_days == 30
    assert [c.slug for c in cfg.labs] == [
        "openai", "anthropic", "google", "huggingface", "nvidia", "cohere",
        "ai2", "apple", "amazon", "mistral", "microsoft", "deepseek",
    ]

def test_labs_are_read(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text(
        "labs:\n  window_days: 14\n  companies:\n"
        "    - name: Acme\n      slug: acme\n      feeds:\n"
        "        - {name: Acme News, url: 'rsshub:/acme/news', tier: a, kind: research}\n",
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg.labs_window_days == 14
    assert cfg.labs == [Company("Acme", "acme", [LabFeed("Acme News", "rsshub:/acme/news", "en", "a", "research")])]

@pytest.mark.parametrize(("body", "key"), [
    ("window_days: 0", "labs.window_days"),
    ("companies: {}", "labs.companies"),
    ("companies: [{name: A, slug: 'Bad Slug', feeds: [{name: f, url: 'https://a.test/f'}]}]", "slug"),
    ("companies: [{name: A, slug: a, feeds: []}]", "feeds"),
    ("companies: [{name: A, slug: a, feeds: [{name: f, url: 'https://a.test/f', kind: blog}]}]", "kind"),
    ("companies: [{name: A, slug: a, feeds: [{name: f, url: 'https://a.test/f'}]},"
     " {name: B, slug: a, feeds: [{name: g, url: 'https://b.test/f'}]}]", "slug"),
    ("companies: [{name: A, slug: a, feeds: [{name: f, url: 'https://a.test/f'},"
     " {name: f, url: 'https://a.test/g'}]}]", "name"),
])
def test_invalid_labs_name_key(tmp_path, body, key):
    path = tmp_path / "c.yaml"
    path.write_text(f"labs:\n  {body}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=key):
        load_config(path)
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_config.py -q` — expect FAIL (`Company` not defined).

- [ ] **Step 3: Implement** in `config.py`. Move the per-entry checks of `_feeds` into `_feed(entry, prefix: str) -> Feed` and reuse it from a new `_companies(section: dict) -> list[Company]`. Slugs match `[a-z0-9-]+` and are unique; feed names are unique across all companies (a feed name identifies its company later). A missing `labs.companies` gives the defaults; an empty list is allowed. `_DEFAULT_LABS`:

| slug | name | feed name | url | tier | kind |
|---|---|---|---|---|---|
| openai | OpenAI | OpenAI Blog | `https://openai.com/blog/rss.xml` | a | news |
| | | OpenAI Research | `rsshub:/openai/research` | a | research |
| anthropic | Anthropic | Anthropic News | `rsshub:/anthropic/news` | a | news |
| | | Anthropic Research | `rsshub:/anthropic/research` | a | research |
| | | Anthropic Engineering | `rsshub:/anthropic/engineering` | a | engineering |
| google | Google | Google DeepMind | `https://deepmind.google/blog/rss.xml` | a | news |
| | | Google Research | `rsshub:/google/research` | a | research |
| | | Google AI Blog | `https://blog.google/technology/ai/rss/` | b | news |
| huggingface | Hugging Face | Hugging Face Blog | `https://huggingface.co/blog/feed.xml` | b | engineering |
| nvidia | NVIDIA | NVIDIA Generative AI | `https://blogs.nvidia.com/blog/category/generative-ai/feed/` | b | news |
| cohere | Cohere | Cohere Blog | `rsshub:/cohere/blog` | b | news |
| ai2 | Allen AI | Ai2 Blog | `https://allenai.org/rss.xml` | b | research |
| apple | Apple | Apple Machine Learning | `https://machinelearning.apple.com/rss.xml` | b | research |
| amazon | Amazon | Amazon Science | `https://www.amazon.science/index.rss` | b | research |
| mistral | Mistral AI | Mistral AI | `rsshub:/mistral/news` | a | news |
| microsoft | Microsoft Research | Microsoft Research | `https://www.microsoft.com/en-us/research/feed/` | b | research |
| deepseek | DeepSeek | DeepSeek News | `rsshub:/deepseek/news` | b | news |

Companies new to the magazine are tier `b` so they do not crowd existing stories out of the daily issue.

- [ ] **Step 4: Run the gates.**

---

### Task 2: Lab entries and their storage

**Files:**
- Create: `ntech_builder/labs.py`
- Modify: `ntech_builder/curate.py`
- Test: `tests/test_labs.py`

**Interfaces:**
- Consumes: `Company`, `LabFeed`, `Config.labs`, `Config.labs_window_days`.
- Produces:
  - `curate.is_unwanted(item: IntelItem, cfg: Config) -> bool` — non-http URL, blocklist or spam.
  - `labs.LabEntry(url, company, kind, title, summary, original_title, original_summary: str, published: datetime)`; `company` is the slug.
  - `labs.entries_from_items(items: list[IntelItem], cfg: Config) -> tuple[list[LabEntry], int]` — entries and the number skipped for having no date.
  - `labs.merge(stored: list[LabEntry], fresh: list[LabEntry], cfg: Config, now: datetime) -> list[LabEntry]` — newest first.
  - `labs.load_labs(path: Path) -> list[LabEntry]`, `labs.save_labs(path: Path, entries: list[LabEntry]) -> None`.

- [ ] **Step 1: Write the failing tests**

```python
NOW = datetime(2026, 10, 9, 12, tzinfo=UTC)
CFG = Config(labs=[Company("Acme", "acme", [
    LabFeed("Acme News", "https://a.test/n"),
    LabFeed("Acme Research", "https://a.test/r", kind="research"),
])])

def item(url="https://a.test/1", feed="Acme News", published=NOW, title="Title", original=None):
    extra = {"feed": feed, "published": published.isoformat() if published else ""}
    if original:
        extra.update(original_title=original, original_description="About it")
    return make_item(url=url, title=title, source=SourceType.RSS, description="About it", extra=extra)

def entries(*items):
    return entries_from_items(list(items), CFG)[0]

def test_entry_takes_company_and_kind_from_its_feed():
    [e] = entries(item(feed="Acme Research", title="عنوان", original="Title"))
    assert (e.company, e.kind, e.title, e.original_title) == ("acme", "research", "عنوان", "Title")

def test_undated_entries_are_skipped_and_counted():
    assert entries_from_items([item(published=None)], CFG) == ([], 1)

def test_same_url_keeps_the_specific_kind():
    merged = merge([], entries(item(), item(feed="Acme Research")), CFG, NOW)
    assert [e.kind for e in merged] == ["research"]

def test_window_company_and_order():
    old = item(url="https://a.test/old", published=NOW - timedelta(days=31))
    newer = item(url="https://a.test/new")
    older = item(url="https://a.test/mid", published=NOW - timedelta(days=2))
    gone = replace(entries(item(url="https://b.test/1"))[0], company="removed")
    merged = merge([gone], entries(old, older, newer), CFG, NOW)
    assert [e.url for e in merged] == ["https://a.test/new", "https://a.test/mid"]

def test_future_date_is_clamped_to_now():
    [e] = merge([], entries(item(published=NOW + timedelta(days=3))), CFG, NOW)
    assert e.published == NOW

def test_late_translation_replaces_english_but_not_the_reverse():
    english = entries(item(title="Title"))
    arabic = entries(item(title="عنوان", original="Title"))
    assert merge(english, arabic, CFG, NOW)[0].title == "عنوان"
    assert merge(arabic, english, CFG, NOW)[0].title == "عنوان"

def test_blocklist_applies_to_stored_entries():
    stored = entries(item(title="Crypto giveaway"))
    cfg = replace(CFG, block_words=["giveaway"])
    assert merge(stored, [], cfg, NOW) == []

def test_round_trip_and_damaged_files(tmp_path):
    path = tmp_path / "labs.json"
    assert load_labs(path) == []
    stored = entries(item())
    save_labs(path, stored)
    assert load_labs(path) == stored
    path.write_text(json.dumps([{"url": "x"}, *json.loads(path.read_text("utf-8"))]), "utf-8")
    assert load_labs(path) == stored
    path.write_text("{not json", "utf-8")
    assert load_labs(path) == []
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_labs.py -q` — expect FAIL (no module).

- [ ] **Step 3: Implement.** `is_unwanted` in `curate.py` reuses `_http_url`, `_blocked_word`, `_blocked_domain`, `_is_spam`. In `merge`, key by URL; a stored entry keeps its fields, except that an Arabic `title` or `summary` replaces a non-Arabic one (`is_arabic`); a non-`news` kind replaces `news`; `published` is clamped to `now`; entries older than `cfg.labs_window_days`, of unconfigured companies, or unwanted are dropped. `save_labs` writes to a temporary sibling and renames.

- [ ] **Step 4: Run the gates.**

---

### Task 3: Collection and build wiring

**Files:**
- Modify: `ntech_builder/collect.py`, `ntech_builder/cli.py`, `ntech_builder/config.py`, `ntech.yaml`
- Test: `tests/test_collect.py`, `tests/test_cli.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: everything from Tasks 1–2; `fetch_feeds(feeds, limit, rsshub_url, now, max_ages)`.
- Produces:
  - `collect.Collected(NamedTuple)`: `items: list[IntelItem]`, `errors: list[str]`, `labs: list[IntelItem]`.
  - `collect.collect(cfg) -> Collected`.
  - `collect.daily_slice(entries: list[IntelItem], cfg: Config, now: datetime) -> list[IntelItem]` — copies.
  - In `_build`, a local `lab_entries: list[LabEntry]` that Task 4 hands to the renderer.

- [ ] **Step 1: Write the failing tests**

```python
def test_daily_slice_matches_the_old_window_and_limit():
    cfg = Config(limit_per_feed=2)
    def entry(n, age_hours, tier="b"):
        return make_item(url=f"https://a.test/{n}", source=SourceType.RSS, extra={
            "feed": "F", "tier": tier, "rank": n,
            "published": (NOW - timedelta(hours=age_hours)).isoformat()})
    entries = [entry(0, 1), entry(1, 100), entry(2, 2), entry(3, 3)]
    got = daily_slice(entries, cfg, NOW)
    assert [(i.url[-1], i.extra["rank"]) for i in got] == [("0", 0), ("2", 1)]
    got[0].title = "changed"
    assert entries[0].title != "changed"
```

Also in `test_collect.py`: with `fetch_feeds` replaced by a fake that records its calls and returns entries only for lab feeds, `collect(cfg).labs` holds them all and `.items` holds the slice; a fake that raises for lab feeds yields `labs == []`, an error containing `"labs:"`, and the other items intact.

In `test_cli.py`:

```python
def test_online_build_stores_lab_entries(tmp_path, monkeypatch):
    # collect returns the offline fixture as items and one dated lab item of "Anthropic News"
    ...
    stored = json.loads((data / "labs.json").read_text(encoding="utf-8"))
    assert [(e["company"], e["url"]) for e in stored] == [("anthropic", "https://anthropic.test/a")]

def test_offline_build_keeps_stored_labs(tmp_path, monkeypatch):
    # data/labs.json holds one entry dated a day before NOW_BUILD
    ...
    assert [e["url"] for e in stored] == ["https://anthropic.test/a"]
```

Update the existing `collect` lambdas to return `Collected(...)`, and in `test_config.py` remove the moved names from `DEFAULT_FEEDS` and add:

```python
def test_yaml_labs_match_defaults():
    assert load_config(REPO_ROOT / "ntech.yaml").labs == Config().labs

def test_a_feed_cannot_be_in_both_lists(tmp_path):
    # the same url under feeds and under a company
    with pytest.raises(ConfigError, match="listed twice"):
        load_config(path)
```

- [ ] **Step 2: Run** the three test files — expect FAIL.

- [ ] **Step 3: Implement.**
  - `collect`: fetch lab feeds with limit `200` (the OpenAI feed carries its whole archive) and, per tier, `max(timedelta(days=cfg.labs_window_days), max_age_for(tier, cfg))`, inside its own `try` that appends `labs: <error>`; the per-feed errors it returns join `errors`, so the build names each failing feed. `daily_slice` keeps, per feed and in order, entries that are undated or within `max_age_for(tier)`, the first `limit_per_feed`, renumbering `extra["rank"]`; copies have their own `extra` and `tags`, because translation and previews change daily items in place.
  - `cli._build`: translate daily items first, then lab items, with the same translator. Then `entries_from_items`, `merge` with `load_labs(data_dir / "labs.json")`, and `save_labs` at once — a build that later aborts must not lose posts. Offline: no fresh entries. Print `المختبرات: N منشورًا` and, when non-zero, `تُخطّي K بلا تاريخ نشر`.
  - Remove the company feeds from `_DEFAULT_FEEDS` and `ntech.yaml`, add the `labs:` block to `ntech.yaml`, and reject in `load_config` a URL present in both.

- [ ] **Step 4: Run the gates.**

---

### Task 4: The page, the tab and the strip

**Files:**
- Create: `ntech_builder/templates/labs.html`
- Modify: `ntech_builder/render.py`, `ntech_builder/layout.py`, `ntech_builder/cli.py`, `ntech_builder/templates/issue.html`, `ntech_builder/templates/partials/masthead.html`, `ntech_builder/templates/partials/footer.html`, `ntech_builder/static/styles.css`
- Test: `tests/test_render.py`, `tests/test_layout.py`

**Interfaces:**
- Consumes: `LabEntry`, `lab_entries` in `_build`.
- Produces:
  - `render_site(out_dir, current, archive, cfg, pdfs, labs: list[LabEntry] = ())`.
  - `layout.page_urls(front: FrontPage, breaking: Story | None) -> set[str]`.
  - Markup Task 5 relies on: `[data-lab-controls]` (rendered `hidden`) holding `button[data-company]`, `button[data-kind]` (the «all» button of each has an empty value and `aria-pressed="true"`), `input[data-lab-search]`; `.lab-day` groups; `li.lab-entry` with `data-company`, `data-kind`, `data-published` (ISO), `data-search` (lowercased title, summary and both originals) and a hidden `.lab-new`; a hidden `[data-lab-empty]` «لا نتائج مطابقة».

- [ ] **Step 1: Write the failing tests**

```python
def lab(url="https://a.test/1", company="anthropic", kind="news", title="إعلان",
        original="Announcement", published=NOW):
    return LabEntry(url, company, kind, title, "ملخص", original, "Summary", published)

def render(tmp_path, issue, labs):
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {}, labs=labs)
    return out

def test_labs_page_tab_and_entry(tmp_path, issue):
    out = render(tmp_path, issue, [lab(kind="research")])
    page = (out / "labs.html").read_text(encoding="utf-8")
    for text in ("المختبرات", "Anthropic", "أبحاث", "إعلان", "Announcement", 'data-company="anthropic"'):
        assert text in page
    assert 'data-company="openai"' not in page
    index = (out / "index.html").read_text(encoding="utf-8")
    nav = index[index.index('class="sections"'):index.index("</nav>")]
    assert nav.index("الرئيسية") < nav.index("labs.html") < nav.index("sections/")
    assert "من المختبرات" in index

def test_day_headings_follow_site_timezone(tmp_path, issue):
    late = datetime(2026, 10, 8, 22, 0, tzinfo=UTC)
    page = (render(tmp_path, issue, [lab(published=late)]) / "labs.html").read_text("utf-8")
    assert "اليوم" in page and "أمس" not in page

def test_lab_text_is_escaped(tmp_path, issue):
    page = (render(tmp_path, issue, [lab(original='"><script>x</script>')]) / "labs.html").read_text("utf-8")
    assert "<script>x" not in page

def test_strip_holds_five_entries_not_already_on_the_page(tmp_path, issue):
    shown = issue.sections[0].stories[0].url
    labs = [lab(url=shown), *[lab(url=f"https://a.test/{n}") for n in range(7)]]
    index = (render(tmp_path, issue, labs) / "index.html").read_text("utf-8")
    strip = index[index.index('class="wrap lab-strip"'):].split("</section>")[0]
    assert shown not in strip
    assert strip.count("<li") == 5

def test_without_entries_there_is_no_page_tab_or_strip(site):
    index = (site / "index.html").read_text(encoding="utf-8")
    assert not (site / "labs.html").exists()
    assert "labs.html" not in index and "من المختبرات" not in index
```

In `test_layout.py`: `page_urls` returns the URL of every story in `cover`, `cover_lines`, `top`, `rising`, `briefs`, `repos`, each department's `lead` and `rest`, each `also` section, and `breaking`.

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_render.py tests/test_layout.py -q` — expect FAIL.

- [ ] **Step 3: Implement.**
  - `render.py`: `has_labs` joins `shared`; a `_labs_page(labs, current, cfg)` returns `days` (labelled with `_day_label` in the site's timezone against `current.date`), `companies` as `(slug, name, count)` in config order and only those with entries, and `kinds` present. Render `labs.html` with `active="labs"`, and pass `lab_strip` (first 5 entries whose URL is not in `page_urls`) to `index.html` only, so archived issues have no strip.
  - `labs.html`: extends `base.html`; `.section-head` with `h2` «المختبرات» and the line «ما أعلنته الشركات بنفسها خلال آخر 30 يومًا» (number from `cfg.labs_window_days`); filter bars reuse the `.channel-filter` class. Each entry: company, kind, title linking to the source (`ltr_text`), `summary | dek(260)`, and the original title in `<p lang="en" dir="ltr">` only when it differs from the title.
  - Strip: `<section class="wrap lab-strip">` after the top stories, `.block-head` with «من المختبرات» and a «كل الإعلانات» link; each `li` shows company and title.
  - Nav tab right after «الرئيسية»; footer link under «المجلة»; both only when `has_labs`.
  - `styles.css`: a single reading column for the timeline (`max-width: 820px`), the strip as five columns, one column at 760px; colours and fonts from the existing variables.
  - `cli.py`: pass `lab_entries` through both `_render_or_abort` calls.

- [ ] **Step 4: Run the gates.**

---

### Task 5: Filtering, search, new marks, README

**Files:**
- Modify: `ntech_builder/static/app.js`, `ntech_builder/static/styles.css`, `README.md`

**Interfaces:**
- Consumes: the markup listed in Task 4.

- [ ] **Step 1: Implement** a `// ---------- Labs ----------` block in `app.js`: unhide the controls; an entry shows when company, kind and the trimmed lowercased query all match; hide `.lab-day` groups with nothing visible; show `[data-lab-empty]` when nothing is. New marks: `localStorage["ntech-labs-seen"]` holds the newest `data-published` seen; unhide `.lab-new` on later entries, then store the page's newest. Comparing with what was last seen, not with the visit time, still marks a post that was collected after an earlier visit. No marks on a first visit; storage errors are ignored.
- [ ] **Step 2: Style** hidden states (`.lab-entry[hidden], .lab-day[hidden] { display: none; }`), the search input and the «جديد» mark.
- [ ] **Step 3: Verify in a browser** with a real build (`./start.sh`): filter by company and kind together; search an English and an Arabic word; search nonsense shows «لا نتائج مطابقة»; set `ntech-labs-seen` to an old date, reload, see «جديد»; at 375px wide nothing scrolls sideways; dark theme readable; with scripts blocked the whole timeline shows and no controls.
- [ ] **Step 4: Document** in `README.md`: the `labs` keys in the settings table, `labs.py` in the module table, `data/labs.json` under persistent state, the page under «شكل المجلة».
- [ ] **Step 5: Run the gates.**
