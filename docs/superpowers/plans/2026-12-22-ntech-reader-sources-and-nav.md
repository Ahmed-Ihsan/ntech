# Reader Sources and Grouped Navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A grouped two-row navigation bar, and a «خلاصتي» page where each reader chooses which sources to follow.

**Architecture:** The site stays static. The build renders every candidate story into `mine.html` with its source name as `data-source`; the browser hides stopped sources there and on section pages, keeping the choice in `localStorage`. Navigation groups are data in `models.py`, turned into a render model by a new `nav.py`.

**Tech Stack:** Python 3.11, Jinja2, plain CSS and JavaScript (no new dependencies), pytest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-22-ntech-reader-sources-and-nav-design.md`

## Global Constraints

- Never modify `trend-radar-main/` or `magazine/`.
- Runtime deps stay: jinja2, pyyaml, yt-dlp, stdlib, `trend_radar`. Add nothing.
- Jinja2 autoescape is always on; never mark source-derived text `|safe`.
- Tests never touch the network.
- No comments that reference tasks, plans, phases or "for now"; comments explain why, not what.
- **Do not run `git add` or `git commit`; the reviewer commits.** Tasks therefore end at the gates, not at a commit.
- Gates after every task, from the repo root, both clean: `.venv/bin/pytest -q` and `.venv/bin/ruff check ntech_builder tests`.
- `data/` holds the user's uncommitted build output. Any manual build uses `--data` and `--out` inside a fresh `mktemp -d`, never `data/` or `site/`.
- The interface is Arabic RTL; all copy below is verbatim.

## Browser checks use real data

The fixtures have no lab entries and few sources, so browser checks render the stored issue instead. Save this as `preview.py` in a fresh `mktemp -d` (`T`), run it from the repo root, and serve `$T/site` on an unused port (a used one may serve cached CSS). It reads `data/` and writes only to `$T`. From Task 2 on, keep the `pool=` argument.

```python
import json, sys
from pathlib import Path

from ntech_builder.config import load_config
from ntech_builder.issue import Issue
from ntech_builder.labs import load_labs
from ntech_builder.render import render_site

current = Issue.from_dict(json.loads(Path("data/current.json").read_text(encoding="utf-8")))
pool = [story for section in current.sections for story in section.stories]
render_site(
    Path(sys.argv[1]), current, [], load_config(Path("ntech.yaml")), {},
    labs=load_labs(Path("data/labs.json")),
    pool=pool,
)
```

```bash
.venv/bin/python "$T/preview.py" "$T/site"
.venv/bin/ntech serve --out "$T/site" --port 8791
```

Check at 375px and at an explicit 1280px width.

## Review Focus

1. `ntech-stopped-sources` holds something else (not JSON, a number, an object) → everything shows, and the theme button and other scripts still work. (Task 3, browser check)
2. A source name with an apostrophe or quote (`Tom's Hardware`) → stopping it hides its stories. (Task 2 test, Task 3 check)
3. The reader changes the choice on «خلاصتي», then presses Back to a section page → the section page reflects the new choice. (Task 4 check)
4. The build ignores the AI filter because it rejected too much → «خلاصتي» is not emptied by the same verdicts. (Task 2 test)
5. A stopped source later leaves the config → the «N من M» count still counts only the switches shown. (Task 3 check)

---

### Task 1: Grouped navigation

**Files:**
- Create: `ntech_builder/nav.py`, `tests/test_nav.py`
- Modify: `ntech_builder/models.py` (after `SECTION_SHORT_NAMES`), `ntech_builder/render.py` (`_render_into`, its inner `page`), `ntech_builder/templates/partials/masthead.html`, `ntech_builder/static/styles.css` (the "Section bar" block and the `.sections ul` rule under `max-width: 760px`)
- Test: `tests/test_nav.py`, `tests/test_render.py`

**Interfaces:**
- Produces: `NAV_GROUPS: list[tuple[str, tuple[str, ...]]]` in `models.py`; `build_nav(present: Collection[str], active: str | None) -> list[NavGroup]` in `nav.py`. Member keys are `home`, `mine`, `labs`, `videos` and section slugs. `NavGroup(label: str, href: str, current: str | None, links: list[NavLink])`, `NavLink(label: str, href: str, current: str | None)`; `href` is relative to the site root.

```python
NAV_GROUPS = [
    ("الرئيسية", ("home",)),
    ("خلاصتي", ("mine",)),
    ("الذكاء", ("ai", "labs", "data")),
    ("التطوير", ("web", "mobile", "lang")),
    ("الأنظمة", ("security", "devops", "hardware")),
    ("الأعمال", ("startups", "careers", "misc")),
    ("تقنية عربية", ("arabic",)),
    ("فيديو", ("videos",)),
]
```

Hrefs: `index.html`, `mine.html`, `labs.html`, `videos.html`, `sections/<slug>.html`. Link labels come from `SECTION_SHORT_NAMES`, and `labs` is «المختبرات».

Rules: only present members count; a group with none is omitted; a group's `href` is its first present member. With two or more present members `links` lists them, the active link has `current="page"` and its group `current="true"`. With one, `links` is empty and the group itself has `current="page"` when that member is active.

- [ ] **Step 1: Write the failing tests** in `tests/test_nav.py`

```python
from ntech_builder.models import NAV_GROUPS, SECTIONS
from ntech_builder.nav import build_nav

EVERYTHING = {"home", "mine", "labs", "videos"} | {slug for _topic, slug, _name in SECTIONS}


def test_every_section_belongs_to_exactly_one_group():
    members = [member for _label, group in NAV_GROUPS for member in group]
    for _topic, slug, _name in SECTIONS:
        assert members.count(slug) == 1


def test_groups_in_order():
    assert [group.label for group in build_nav(EVERYTHING, None)] == [
        "الرئيسية", "خلاصتي", "الذكاء", "التطوير", "الأنظمة", "الأعمال", "تقنية عربية", "فيديو",
    ]


def test_marks_the_page_and_its_group():
    group = build_nav(EVERYTHING, "data")[2]
    assert (group.href, group.current) == ("sections/ai.html", "true")
    assert [(link.label, link.current) for link in group.links] == [
        ("الذكاء الاصطناعي", None), ("المختبرات", None), ("البيانات", "page"),
    ]


def test_a_single_present_member_needs_no_second_row():
    nav = build_nav({"home", "mobile"}, "mobile")
    assert [group.label for group in nav] == ["الرئيسية", "التطوير"]
    assert (nav[1].href, nav[1].current, nav[1].links) == ("sections/mobile.html", "page", [])
```

and in `tests/test_render.py`

```python
def test_section_page_marks_its_group_and_itself(tmp_path, issue):
    issue.sections = [
        Section(slug, slug, [synthetic_story(f"https://example.com/{slug}", "عنوان", slug)])
        for slug in ("web", "lang")
    ]
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {})
    html = (out / "sections" / "lang.html").read_text(encoding="utf-8")
    assert 'href="../sections/web.html" aria-current="true">التطوير</a>' in html
    assert 'href="../sections/lang.html" aria-current="page">البرمجة</a>' in html
    assert 'class="members wrap"' not in (out / "index.html").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_nav.py tests/test_render.py -q` — expect FAIL (`NAV_GROUPS` not defined).

- [ ] **Step 3: Implement `NAV_GROUPS` and `build_nav`.** `_render_into`'s `page()` passes `nav=build_nav(present, extra.get("active"))` to every template, where `present` is `home`, the current issue's section slugs, plus `labs` and `videos` when those pages are rendered. `nav_sections` stays: the footer uses it.

- [ ] **Step 4: Render two rows in the masthead.** `<ul class="groups wrap">` holds the groups; `<ul class="members wrap">` follows only for the current group when it has links. Each anchor is written as `href="{{ root }}…"` then ` aria-current="…"`, with nothing else between them and the label. Set `style="--group-rows: {{ (nav | length + 3) // 4 }}"` on the `<nav>`.

- [ ] **Step 5: Style the rows.**
  - Desktop: the whole `nav.sections` stays `position: sticky; top: 0`. `.groups` spreads its items; `.members` sits below on `var(--soft)`, items 24px apart, aligned to the start.
  - `[aria-current]` (any value) gets the red colour and underline.
  - At `max-width: 760px`: `.groups` is a grid of `repeat(4, minmax(0, 1fr))` with links exactly 40px high; `.members` is centred; `.sections { top: calc(var(--group-rows) * -40px - 2px) }` so only the second row stays pinned; `.sections:not(:has(.members)) { position: static }`.
  - No horizontal scrolling in either row; remove the old scroll rules.
  - `print.css` already hides `.sections`; leave it.

- [ ] **Step 6: Run both gates** — expect PASS.

- [ ] **Step 7: Check in the browser** (see "Browser checks use real data"; without `pool=` until Task 2). On the home page and one section page: `document.documentElement.scrollWidth` equals the viewport width; every group is visible; after scrolling down on a section page at 375px only the second row is pinned.

---

### Task 2: The «خلاصتي» page and its stories

**Files:**
- Create: `ntech_builder/templates/mine.html`
- Modify: `ntech_builder/ai.py`, `ntech_builder/cli.py` (`_select_with_ai`, `_render_or_abort`, `_build`), `ntech_builder/render.py` (`render_site`, `_render_into`), `ntech_builder/templates/partials/footer.html` (a «خلاصتي» link first in the «المجلة» list, when the page exists)
- Test: `tests/test_ai.py`, `tests/test_cli.py`, `tests/test_render.py`

**Interfaces:**
- Consumes: `build_nav`; `to_story(item, history) -> Story` from `issue.py`; `Story.source_name`.
- Produces: `ai.without_rejected(items: list[IntelItem], cfg: Config, decisions: dict[str, Verdict]) -> list[IntelItem]`; `render_site(..., labs=(), pool: list[Story] | tuple = ())`; `mine.html` with `<ul class="index feed-list">` whose `<li data-source="{{ story.source_name }}">` holds one story; template flag `has_mine`.

- [ ] **Step 1: Write the failing tests**

`tests/test_ai.py`:

```python
def test_without_rejected_applies_stored_verdicts():
    bad, good, unjudged = (_candidate(f"https://a.test/{n}") for n in ("bad", "good", "new"))
    arabic = _candidate("https://a.test/ar", lang="ar")
    decisions = {bad.url: Verdict(0.0, 0.0), good.url: GOOD, arabic.url: Verdict(0.0, 0.0)}

    kept = ai.without_rejected([bad, good, unjudged, arabic], _cfg(), decisions)

    assert [item.url for item in kept] == [good.url, unjudged.url, arabic.url]
```

`tests/test_cli.py` — a new test, and one added assertion:

```python
def test_feed_page_holds_every_unrejected_candidate(tmp_path, monkeypatch):
    rejected: list[str] = []

    def judge(records, cfg):
        if not rejected:
            rejected.append(next(r["url"] for r in records if r["source"] != "youtube"))
        return {r["url"]: Verdict(0.0 if r["url"] == rejected[0] else 0.9, 0.0) for r in records}

    args = _ai_build_args(tmp_path, monkeypatch)
    (tmp_path / "ai.yaml").write_text(
        "build:\n  min_items: 5\n  translate: false\nai:\n  enabled: true\n"
        "issue:\n  max_stories: 10\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cli, "run_jev", judge)

    assert cli.main(args) == 0

    page = (tmp_path / "site" / "mine.html").read_text(encoding="utf-8")
    assert page.count('data-source="') > 10
    assert str(escape(rejected[0])) not in page
    assert len(_story_urls(tmp_path / "data")) <= 10
```

(`from markupsafe import escape` at the top.) In `test_build_ignores_ai_when_it_rejects_everything` add: `assert 'data-source="' in (tmp_path / "site" / "mine.html").read_text("utf-8")`.

`tests/test_render.py`:

```python
def test_mine_page_lists_the_pool_by_source(tmp_path, issue):
    story = synthetic_story("https://example.com/pool", "<b>x</b>", "web")
    story.source_label = "Tom's Hardware"
    out = tmp_path / "site"
    render_site(out, issue, [], Config(), {}, pool=[story])
    html = (out / "mine.html").read_text(encoding="utf-8")
    assert 'data-source="Tom&#39;s Hardware"' in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert 'href="mine.html" aria-current="page">خلاصتي</a>' in html


def test_without_a_pool_there_is_no_mine_page(site):
    assert not (site / "mine.html").exists()
    assert "mine.html" not in (site / "index.html").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_ai.py tests/test_cli.py tests/test_render.py -q` — expect the new tests to FAIL.

- [ ] **Step 3: Implement `without_rejected`** with the same judgeable and threshold rules `filter_selection` uses.

- [ ] **Step 4: Build the pool in `cli.py`.** `_select_with_ai` returns `(kept, rejected, pool)`: `pool` is `without_rejected(curated, cfg, decisions)`, or all of `curated` when the filter is ignored. Without the AI filter the pool is `curated`. Convert with `to_story` after `_add_previews` (it fills the items in place) and before `history.prune`. Pass it to both `_render_or_abort` calls. It does not go into `Issue`.

- [ ] **Step 5: Render the page** in the order the pool arrives (best first), only when the pool is not empty, with `active="mine"` and `mine` added to the nav's `present`. The template has a `section-head` titled «خلاصتي» with the line «قصص من مصادرك، الأهم أولًا» (no count: it would be wrong once a source is stopped), then the list, each entry `item(story, root, level="h2", summary=150)`. Pictures already load lazily.

- [ ] **Step 6: Run both gates** — expect PASS.

---

### Task 3: The source picker

**Files:**
- Create: `ntech_builder/sources.py`, `tests/test_sources.py`
- Modify: `ntech_builder/templates/mine.html`, `ntech_builder/render.py`, `ntech_builder/static/app.js`, `ntech_builder/static/styles.css`, `ntech_builder/static/print.css`
- Test: `tests/test_sources.py`, `tests/test_render.py`

**Interfaces:**
- Consumes: `mine.html` markup from Task 2.
- Produces: `source_groups(cfg: Config, pool: list[Story]) -> list[SourceGroup]`, `SourceGroup(label: str, sources: list[tuple[str, int]])` (name, stories in pool). In `app.js`: `readStopped(): Set<string>`, used again in Task 4; storage key `ntech-stopped-sources`, a JSON array of source names.

Groups, in order; empty ones omitted; a name appears once, in the first group that claims it:

| label | members |
|---|---|
| المنصات | `SOURCE_NAMES` of `cfg.sources` except `youtube` and `rss`; also any pool source no other row claims |
| الصحافة العالمية | `cfg.feeds` not in the next row |
| المصادر العربية | `cfg.feeds` with `lang == "ar"` or `is_arabic(name)` |
| المختبرات | feed names of every `cfg.labs` company |
| يوتيوب | pool sources of stories with `source == "youtube"` not claimed above |

Configured sources are listed even with zero stories.

- [ ] **Step 1: Write the failing tests** in `tests/test_sources.py`

```python
def test_groups_configured_and_seen_sources():
    cfg = Config(
        sources=["github", "youtube"],
        feeds=[
            Feed("The Record", "https://a.test/1"),
            Feed("عرب هاردوير", "https://a.test/2", lang="ar"),
            Feed("ومضة", "https://a.test/3"),
        ],
        labs=[Company("OpenAI", "openai", [LabFeed("OpenAI Blog", "https://a.test/4")])],
    )
    video = _story("Matt Wolfe", source="youtube")
    other = _story("", source="reddit")
    groups = source_groups(cfg, [_story("The Record"), _story("The Record"), video, other])

    assert [(group.label, group.sources) for group in groups] == [
        ("المنصات", [("GitHub", 0), ("Reddit", 1)]),
        ("الصحافة العالمية", [("The Record", 2)]),
        ("المصادر العربية", [("عرب هاردوير", 0), ("ومضة", 0)]),
        ("المختبرات", [("OpenAI Blog", 0)]),
        ("يوتيوب", [("Matt Wolfe", 1)]),
    ]
```

`_story(label, source="rss")` is a local helper building a `Story` with `source_label=label`.

and in `tests/test_render.py`, added to `test_mine_page_lists_the_pool_by_source`: `assert 'value="Tom&#39;s Hardware"' in html`.

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_sources.py tests/test_render.py -q` — expect FAIL.

- [ ] **Step 3: Implement `source_groups`** and pass `source_groups=…` to `mine.html`.

- [ ] **Step 4: Add the picker markup** above the list, shipped `hidden`: a closed `<details class="source-picker" data-source-picker>` whose summary is «اختر مصادرك» with `<span data-source-count>`; inside, one `<fieldset>` per group with a legend, buttons «تشغيل الكل» / «إيقاف الكل» (`data-group-all="on"` / `"off"`), and one `<label><input type="checkbox" value="name" checked> <bdi>name</bdi> <span>count</span></label>` per source. Below the picker, hidden: `<p data-source-empty role="status">لا قصص من المصادر المشغّلة. شغّل مصادر أخرى من «اختر مصادرك».</p>`.

- [ ] **Step 5: Add the behaviour to `app.js`.**
  - `readStopped` returns an empty set for missing, unreadable or non-array values and keeps only strings; every storage access is in `try`.
  - The stopped set lives in memory; saving is best effort, so a failed save never snaps a switch back. One `apply()` first sets every checkbox from the set (a restored form can disagree with it), then the stories.
  - On a change: update the set, save, set `hidden` on each `.feed-list > li` by its `data-source`, show the empty message when all are hidden, set the count to «N من M مصدرًا مشغّلة» counting the checkboxes present.
  - A group button changes only its own fieldset. Names stopped but not shown stay stored.
  - Apply on load, then un-hide the picker. On `pageshow`, re-read storage and apply.

- [ ] **Step 6: Style it** with the existing tokens: toggles in `repeat(auto-fill, minmax(200px, 1fr))`, one column at 375px is fine; add `[hidden]` rules wherever a `display` value would override it. Add `.source-picker, .source-note` to the `print.css` hide list.

- [ ] **Step 7: Run both gates** — expect PASS.

- [ ] **Step 8: Check in the browser:**
  - Stop one source, reload: its stories stay hidden and its box stays unchecked.
  - «إيقاف الكل» in every group shows the empty message; «تشغيل الكل» restores the list.
  - For each of `"{"`, `"5"`, `'{"a":1}'`: `localStorage.setItem("ntech-stopped-sources", <value>)`, reload → everything shows, no console error, theme button works.
  - `localStorage.setItem("ntech-stopped-sources", '["Gone Source"]')`, reload → the count reads M من M.
  - If a source name contains an apostrophe, stopping it hides its stories (otherwise rename one in `preview.py` with `pool[0].source_label = "Tom's Hardware"`).

---

### Task 4: Section pages follow the choice

**Files:**
- Modify: `ntech_builder/templates/section.html`, `ntech_builder/static/app.js`, `ntech_builder/static/styles.css`, `README.md`
- Test: `tests/test_render.py`

**Interfaces:**
- Consumes: `readStopped()` from Task 3; `has_mine` from Task 2.
- Produces: `data-source` on `.page-lead` and on each `.index > li` of a section page; `<p class="source-note" data-source-note hidden>`.

- [ ] **Step 1: Write the failing test**

```python
def test_section_page_names_each_story_source(site, issue):
    section = issue.sections[0]
    html = (site / "sections" / f"{section.slug}.html").read_text(encoding="utf-8")
    assert html.count('data-source="') == len(section.stories)
    assert "data-source-note" in html
```

- [ ] **Step 2: Run** `.venv/bin/pytest tests/test_render.py -q` — expect FAIL.

- [ ] **Step 3: Mark up the page.** The note sits between the page head and the lead: a `<span>` for the sentence, a button «اعرضها», and, only when `has_mine`, a hidden link «خلاصتي» to `{{ root }}mine.html`.

- [ ] **Step 4: Add the behaviour.** Hide every `[data-source]` whose source is stopped; do not promote another story into the lead. With N hidden, show the note with the matching sentence:
  - 1: «أُخفيت قصة واحدة من مصادر أوقفتها»
  - 2: «أُخفيت قصتان من مصادر أوقفتها»
  - `n % 100` from 3 to 10: «أُخفيت N قصص من مصادر أوقفتها»
  - otherwise: «أُخفيت N قصة من مصادر أوقفتها»

  Show the «خلاصتي» link only when every story is hidden. «اعرضها» reveals all and hides the note without writing storage. Re-apply on `pageshow` only when `event.persisted`: it also fires after the first load, which would undo «اعرضها». Add `.page-lead[hidden], .source-note[hidden] { display: none }`.

- [ ] **Step 5: Document it.** In `README.md`, under the description of the site, two bullets: «خلاصتي» (each reader chooses sources, kept in the browser; home, labs, video, archive and PDF are unaffected) and the grouped bar (`NAV_GROUPS` in `models.py`).

- [ ] **Step 6: Run both gates** — expect PASS.

- [ ] **Step 7: Check in the browser:** stop the lead's source → the lead is gone, the sentence matches the count, «اعرضها» brings it back and a reload hides it again. Stop every source in the section → sentence, button and «خلاصتي» link show. Change the choice on «خلاصتي», press Back → the section page reflects it.

- [ ] **Step 8: Measure one real build.** It collects, translates and runs the model, so run it in the background: `T=$(mktemp -d); cp -r data "$T/data"; .venv/bin/ntech build --data "$T/data" --out "$T/site"`. Report the number of stories in `mine.html`, its size, and the build time; open it at 375px and confirm the picker and a source toggle work. `site/` still holds the old build: tell the user to run `./start.sh`.
