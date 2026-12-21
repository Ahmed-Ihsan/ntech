# Local AI News Filter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** يستبعد البناء المحلي الأخبار غير التقنية والإعلانات بحكم نموذج Jev المحلي.

**Architecture:** عامل منفصل (`jev_worker.py`) يشغّل النموذج بمفسّر Python خارجي ويتبادل JSON. `ai.py` يشغّله ويحفظ الأحكام ويعيد اختيار العدد. `cli.py` يستدعيه بين `curate` و`assemble`.

**Tech Stack:** Python ≥ 3.11 stdlib (`subprocess`, `json`)، وJev-Style 0.8B v3 GGUF على المعالج.

**Spec:** `docs/superpowers/specs/2026-12-22-ntech-local-ai-filter-design.md`

## Global Constraints

- لا تبعيات جديدة في المشروع؛ `tokenizers` و`numpy` يخصان مفسّر العامل فقط.
- الاختبارات بلا شبكة وبلا نموذج.
- لا `git add` ولا `git commit`.
- لا تعديل على `trend-radar-main/` أو `magazine/`.
- البوابتان: `.venv/bin/pytest -q` و`.venv/bin/ruff check ntech_builder tests`.

## Review Focus

- مفسّر أو مجلد نموذج غير موجود: يكتمل البناء مع تحذير (Task 2).
- العامل يتجاوز المهلة في منتصف الدفعة: تبقى الأحكام المكتملة (Task 2).
- أسطر دخيلة أو رابط مجهول أو قيمة خارج [0,1] في مخرجات العامل: تُتجاهل (Task 2).
- `ai_decisions.json` تالف: يُتجاهل ولا يوقف البناء (Task 2).
- النموذج يرفض كل شيء: لا يتعطل العدد، ويُتجاهل الفرز (Task 3).

---

### Task 1: الإعداد

**Files:** Modify `ntech_builder/config.py`; Test `tests/test_config.py`

**Interfaces — Produces:** حقول `Config`: `ai_enabled: bool = False`, `ai_jev_dir: str = "~/models/jev-v3-gguf"`, `ai_python: str = "python3"`, `ai_min_tech: float = 0.2`, `ai_max_promo: float = 0.7`، تُقرأ من قسم `ai` بالمفاتيح `enabled, jev_dir, python, min_tech, max_promo`.

- [ ] اكتب الاختبارات:

```python
def test_ai_defaults_to_disabled(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("", encoding="utf-8")
    cfg = load_config(path)
    assert (cfg.ai_enabled, cfg.ai_min_tech, cfg.ai_max_promo) == (False, 0.2, 0.7)

def test_ai_section_is_read(tmp_path):
    path = tmp_path / "c.yaml"
    path.write_text("ai:\n  enabled: true\n  jev_dir: /m\n  max_promo: 0.8\n", encoding="utf-8")
    cfg = load_config(path)
    assert (cfg.ai_enabled, cfg.ai_jev_dir, cfg.ai_max_promo) == (True, "/m", 0.8)

@pytest.mark.parametrize("line", ["min_tech: 1.5", "max_promo: -0.1", "enabled: 3"])
def test_ai_rejects_bad_values(tmp_path, line):
    path = tmp_path / "c.yaml"
    path.write_text(f"ai:\n  {line}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="ai\\."):
        load_config(path)
```

- [ ] شغّل `.venv/bin/pytest tests/test_config.py -q` وتأكد من الفشل.
- [ ] نفّذ بأدوات القراءة الموجودة (`_section`, `_boolean`, `_string`, `_number`) مع رفض العتبة خارج [0,1].
- [ ] شغّل البوابتين: نجاح.

### Task 2: العامل و`ai.py`

**Files:** Create `ntech_builder/ai.py`, `ntech_builder/jev_worker.py`; Test `tests/test_ai.py`

**Interfaces — Consumes:** حقول Task 1، و`curate.select`, `curate.clean_summary`.

**Produces:**
- `@dataclass(frozen=True) Verdict(tech: float, promo: float)`
- `load_decisions(path: Path) -> dict[str, Verdict]` / `save_decisions(path: Path, decisions: dict[str, Verdict]) -> None`
- `run_jev(records: list[dict], cfg: Config) -> dict[str, Verdict]` — لا يرمي استثناء؛ يطبع التحذير على stderr.
- `filter_selection(candidates: list[IntelItem], cfg: Config, decisions: dict[str, Verdict], judge: Callable[[list[dict]], dict[str, Verdict]]) -> tuple[list[IntelItem], list[IntelItem]]` — يعيد `(kept, rejected)` ويضيف الأحكام الجديدة إلى `decisions`.

**بروتوكول العامل:** `python jev_worker.py <jev_dir>`؛ stdin مصفوفة JSON من `{url, title, summary, source}`؛ stdout سطر `{"url", "tech", "promo"}` لكل خبر مع flush بعد كل سطر.

- `title` و`summary` من `extra["original_title"]` / `extra["original_description"]` إن وُجدا (الملخص عبر `clean_summary`)، و`source` هو `item.source.value`.
- السؤالان (بالنص نفسه الذي قيست به العتبتان)، `noul` و`crit: None`، والقيمة هي `probabilities["true"]`:
  - tech: `This item is about technology.`
  - promo: `This item is an advertisement, a sales deal, or self-promotion rather than news or an informative article.`
- التحميل: `JevStyleDecisionGGUF(jev_dir, quant="Q4_K_M", n_gpu_layers=0, threads=8, many_mode="batched")`.
- العامل يزيل مجلده من `sys.path[0]` قبل الاستيراد، ويضيف `jev_dir`.
- مهلة `run_jev`: `TIMEOUT_BASE_SECONDS = 60` + `TIMEOUT_PER_ITEM_SECONDS = 20` لكل خبر (ثابتان في `ai.py` يصغّرهما اختبار المهلة)، ومسار العامل ثابت `WORKER`، و`jev_dir` يمرّ عبر `expanduser`.

- [ ] اكتب الاختبارات، بعامل وهمي هو سكربت في `tmp_path` يُمرَّر عبر monkeypatch للثابت `ai.WORKER`، و`cfg.ai_python = sys.executable`:
  - `test_rejects_by_thresholds`: tech=0.19 يُرفض، tech=0.2 يبقى، promo=0.7 يُرفض، promo=0.69 يبقى.
  - `test_replacement_is_judged_too`: مع `max_stories=2` وثلاثة مرشحين أولهم مرفوض، `kept` هو الثاني والثالث.
  - `test_cached_verdicts_are_not_rejudged`: `judge` لا يُستدعى لرابط موجود في `decisions`.
  - `test_native_arabic_is_not_judged`: عنصر `extra["lang"] == "ar"` يبقى ولا يُرسل.
  - `test_empty_judge_keeps_items_and_stops`: `judge` يعيد `{}` فيبقى الكل ويُستدعى مرة واحدة.
  - `test_missing_python_returns_empty`: `ai_python="/nonexistent"` يعيد `{}` ويطبع تحذيراً.
  - `test_timeout_keeps_finished_lines`: العامل يطبع سطراً ثم ينام؛ مع تصغير المهلة يبقى الحكم الأول.
  - `test_bad_lines_are_ignored`: سطر ليس JSON، ورابط لم يُطلب، و`tech: 7`، كلها تُتجاهل.
  - `test_corrupt_cache_loads_empty`: ملف فيه `{oops` يعيد `{}`.
  - `test_decisions_round_trip`.
- [ ] تأكد من الفشل، ثم نفّذ، ثم شغّل البوابتين.

### Task 3: الوصل والتشغيل الحقيقي

**Files:** Modify `ntech_builder/cli.py`, `ntech.yaml`, `README.md`; Test `tests/test_cli.py`

**Interfaces — Consumes:** دوال Task 2.

- في `_build`: إذا `cfg.ai_enabled` ولم يُمرَّر `--offline`، يحل `filter_selection` محل `select`.
- إذا `len(kept) < cfg.min_items` بعد الفرز ولكن `select(curated, cfg)` يكفي: يُطبع تحذير ويُستعمل الثاني.
- تُحفظ `data/ai_decisions.json` فور التحكيم، مقتصرة على الروابط التي لها `history.first_seen`.
- يُطبع: `استبعد الذكاء الاصطناعي: N` ثم عنوان أصلي لكل مستبعد. ولا يُحسب المستبعد في `over_cap`.

- [ ] اكتب الاختبارات في `tests/test_cli.py` مع monkeypatch لـ`cli.collect` (عناصر الـfixture) و`cli.run_jev` و`translate: false`:
  - `test_build_drops_rejected_stories`: الرابط المرفوض غائب عن `current.json`، وملف الأحكام موجود.
  - `test_build_ignores_ai_when_it_rejects_everything`: رمز الخروج 0 والعدد مبني.
  - `test_offline_build_never_calls_model`: `run_jev` يرمي `AssertionError` ولا يُستدعى.
- [ ] تأكد من الفشل، ثم نفّذ، وأضف قسم `ai` إلى `ntech.yaml` (بـ`enabled: true`) وفقرة قصيرة في `README.md`، ثم شغّل البوابتين.
- [ ] تحقق حقيقي دون لمس `data/`: انسخ `data/` إلى مجلد مؤقت، وشغّل `.venv/bin/ntech build --data <tmp>/data --out <tmp>/site`. المطلوب: رمز 0، وقائمة المستبعدات مطبوعة، وتشغيل ثانٍ لا يعيد تحكيم الأخبار نفسها.
