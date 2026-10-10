# NTech — agent notes

NTech builds an Arabic (RTL) tech magazine as a static site from Trend Radar data.

- Design: `docs/superpowers/specs/2026-10-09-ntech-auto-builder-design.md`
- Plan: `docs/superpowers/plans/2026-10-09-ntech-auto-builder.md` (tasks are implemented one at a time)

## Rules

- Never modify `trend-radar-main/` (git submodule, used as a library) or `magazine/` (reference template).
- Python ≥ 3.11. Runtime deps: jinja2, pyyaml, yt-dlp (YouTube only, in `youtube.py`), stdlib, and `trend_radar`. Dev: pytest, ruff. Add nothing else.
- Use the existing virtualenv: `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`.
- Tests never touch the network; use `tests/fixtures/items.json` (real `IntelItem.to_dict()` records).
- Jinja2 autoescape is always on; never mark source-derived text `|safe`.
- No comments that reference tasks, plans, phases or "for now"; comments explain why, not what.
- Do not run `git add` or `git commit`; the reviewer commits.

## Gates (run from repo root, both must pass)

```
.venv/bin/pytest -q
.venv/bin/ruff check ntech_builder tests
```
