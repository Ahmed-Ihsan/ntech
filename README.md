# NTech

## ما هو NTech

مجلة تقنية عربية تُبنى تلقائيًا من مصادر مفتوحة (GitHub، Hacker News، Reddit، arXiv، YouTube، dev.to وتغذيات تقنية مختارة): تُجمع أحدث التقارير، وتُترجم إلى العربية، ثم تُصنّف حسب «زخم» انتشارها، وتُنشر موقعًا ثابتًا على GitHub Pages مع أرشيف يومي وملفات PDF.

## كيف يعمل

في كل ثلاث ساعات يجري خط إنتاج واحد: **جمع** العناصر من المصادر ← **فلترتها** (حد أدنى للنتيجة التحريرية وعمر أقصى وقائمة حجب، واستبعاد ما هو خارج المواضيع من المنصات المفتوحة) ← **اختيار** أفضل ~80 خبرًا بحدود لكل مصدر وقسم ← **ترجمتها** إلى العربية ← قياس **الزخم** من سجل الأيام السابقة (مسار، تسارع، شرارة) ← تجميع **عدد** يومي بأقسام (ذكاء اصطناعي، أمن رقمي، ويب…) ← **موقع**: توليد HTML وRSS وPDF في مجلد `site/` ونشرها على GitHub Pages؛ وإن قلّت العناصر عن الحد الأدنى يُجهض البناء ويبقى الموقع السابق كما هو.

## البنية

### نظرة عامة

```mermaid
flowchart LR
    subgraph SRC["المصادر الخارجية"]
        direction TB
        S1["GitHub · Hacker News · Reddit<br/>arXiv · YouTube"]
        S2["dev.to · Lobsters"]
        S3["تغذيات RSS المختارة<br/>(منها تغذية عربية)"]
    end

    TR["trend_radar<br/>(مكتبة، submodule)"]

    subgraph GHA["GitHub Actions — كل 3 ساعات"]
        BUILD["ntech build"]
    end

    DATA[("data/<br/>الحالة الدائمة في git")]
    SITE["site/<br/>HTML · RSS · PDF"]
    PAGES(["GitHub Pages"])
    CFG[/"ntech.yaml"/]

    SRC --> TR --> BUILD
    CFG --> BUILD
    BUILD <--> DATA
    BUILD --> SITE --> PAGES
    DATA -. "commit تلقائي" .-> GHA
```

### خط البناء

```mermaid
flowchart TD
    A["config.py<br/>تحميل ntech.yaml والتحقق منه"] -->|غير صالح| X2(["خروج 2"])
    A --> B["collect.py<br/>جلب المصادر والتغذيات<br/>(فشل مصدر لا يوقف البناء)"]
    B --> C["trend_radar.translate<br/>ترجمة إلى العربية + ذاكرة ترجمة"]
    C --> D["history.py<br/>تسجيل الدرجة لكل رابط"]
    D --> E["curate.py + keywords.py<br/>فلاتر · حجب · سبام · إزالة تكرار<br/>نتيجة تحريرية · تصنيف الأقسام<br/>استبعاد ما خارج الموضوع"]
    E --> S["curate.select<br/>أفضل 80 خبرًا · ≤25٪ لكل مصدر · ≤20 لكل قسم"]
    S -->|"أقل من min_items"| X1(["خروج 1<br/>يبقى الموقع السابق"])
    S --> F["issue.py<br/>تجميد عدد الأمس إن لزم<br/>ثم تجميع العدد الحالي"]
    F --> G["render.py + feed.py<br/>Jinja2 → مجلد مؤقت → استبدال ذرّي لـ site/"]
    G -->|خطأ في القالب| X1
    G --> H["pdf.py<br/>PDF للأعداد المؤرشفة عبر Chrome<br/>(يُتخطّى إن غاب Chrome)"]
    H --> I["حفظ history.json · current.json<br/>وطباعة ملخص البناء"]
```

### الوحدات

| الوحدة | الوظيفة |
|---|---|
| `cli.py` | الأوامر `ntech build` و`ntech serve`، وتنسيق خط البناء كله |
| `config.py` | تحميل `ntech.yaml` والتحقق من كل مفتاح |
| `collect.py` | الجلب عبر Trend Radar والتغذيات، أو القراءة من ملف JSON (`--offline`) |
| `youtube.py` | جلب أحدث فيديوهات قنوات YouTube عبر yt-dlp (طلب واحد لكل قناة) مع تاريخ النشر والمشاهدات؛ يعيد المحاولة مرة ثم يتخطى القناة |
| `curate.py`, `keywords.py` | الفلاتر وإزالة التكرار والنتيجة التحريرية 0–100 وربط كل عنصر بقسم، ثم `select` لاختيار العدد بحدوده |
| `history.py` | سجل الدرجات لآخر 7 أيام وحساب الزخم وبيانات الخط |
| `models.py` | النماذج `Story` و`Section` و`Issue` |
| `issue.py` | ملء مواضع الصفحة، والترقيم، والتجميد عند منتصف الليل، وتحميل الأرشيف |
| `render.py`, `feed.py` | توليد HTML (autoescape دائمًا) وRSS بكتابة ذرّية، ومنها تبويب «فيديو» (`videos.html`) لكل فيديوهات آخر 72 ساعة |
| `pdf.py` | طباعة صفحات الأعداد المؤرشفة إلى PDF عبر Chrome بلا واجهة |
| `ai.py`, `jev_worker.py` | فرز الأخبار المختارة بنموذج قرار محلي، واستبدال ما يُرفض |

### الحالة الدائمة (`data/`)

| المسار | المحتوى |
|---|---|
| `history.json` | نقاط (الوقت، الدرجة) لكل رابط، تُقلَّم إلى 7 أيام |
| `current.json` | العدد الجاري، يُحدَّث بعد كل بناء ناجح |
| `issues/YYYY-MM-DD.json` | الأعداد المجمّدة؛ تُعاد رسمها في كل بناء |
| `pdfs/` | ملفات PDF للأعداد المؤرشفة |
| `translations_ar.json` | ذاكرة الترجمة |
| `ai_decisions.json` | أحكام نموذج الفرز لكل رابط (احتمالات لا قرارات) |

مجلد `site/` ناتج البناء ولا يُحفظ في git.

## التشغيل المحلي

أسرع طريقة (تُنشئ البيئة وتثبّت الاعتماديات وتبني وتعرض الموقع):

```bash
./start.sh
```

أو خطوة بخطوة:

```bash
git clone --recurse-submodules https://github.com/Ahmed-Ihsan/NTech.git
```

```bash
cd NTech
```

```bash
python -m venv .venv
```

```bash
.venv/bin/pip install -e ./trend-radar-main -e ".[dev]"
```

```bash
.venv/bin/ntech build
```

```bash
.venv/bin/ntech serve
```

ثم افتح `http://localhost:8000/`.

للبناء دون شبكة (بيانات تجريبية جاهزة في `tests/fixtures/items.json`):

```bash
.venv/bin/ntech build --offline tests/fixtures/items.json
```

## الإعدادات

كل شيء في `ntech.yaml`:

| المفتاح | الافتراضي | المعنى |
|---|---|---|
| `site.title` | `NTech` | اسم المجلة كما يظهر في العنوان وRSS |
| `site.base_url` | `""` | العنوان الأساسي للموقع (يُستخدم في الروابط المطلقة وRSS) |
| `site.timezone` | `Asia/Riyadh` | المنطقة الزمنية التي يُحدَّد بها تاريخ العدد ومنتصف الليل |
| `build.sources` | `github, hackernews, reddit, arxiv, devto, lobsters, youtube` | قائمة المصادر التي تُجمع منها العناصر (`medium` و`producthunt` متاحان لكنهما مستبعدان لضعف جودتهما) |
| `build.limit_per_source` | `30` | أقصى عدد عناصر تُجمع من كل مصدر |
| `build.limit_per_feed` | `8` | أقصى عدد عناصر تُجمع من كل تغذية RSS من قائمة `feeds` |
| `feeds` | 18 تغذية (انظر `ntech.yaml`) | قائمة تغذيات RSS تملكها المجلة، كل عنصر فيها `{name, url, lang?}` و`lang` الافتراضي `en` ولا يقبل إلا `en` أو `ar` |
| `build.min_items` | `25` | الحد الأدنى للعناصر المختارة للعدد؛ أقل منه يُجهض البناء (رمز الخروج 1) |
| `build.translate` | `true` | ترجمة العناوين والملخصات إلى العربية (مع تخزين مؤقت في `data/`) |
| `filters.min_score` | `20` | الحد الأدنى للنتيجة التحريرية (مئين العنصر داخل مصدره × وزن المصدر) |
| `filters.max_age_hours` | `72` | أقصى عمر للعنصر بالساعات منذ أول ظهور (ولفيديوهات YouTube منذ تاريخ نشرها) |
| `filters.blocklist.words` | `[]` | كلمات يستبعد وجودها في العنوان أو الملخص |
| `filters.blocklist.domains` | `[]` | نطاقات تُستبعد روابطها |
| `filters.require_topic` | `[]` في الكود، والمصادر المفتوحة في `ntech.yaml` | من هذه المصادر يُستبعد العنصر إن لم يطابق قسمًا حقيقيًا (أي وقع في «منوعات»)؛ التغذيات المختارة معفاة |
| `issue.max_stories` | `80` | أقصى عدد أخبار في العدد؛ يُختار الأعلى نتيجة أولًا |
| `issue.max_source_share` | `0.25` | أقصى حصة لمصدر واحد من `max_stories`؛ كل تغذية RSS تُحسب مصدرًا مستقلًا |
| `issue.max_per_section` | `20` | أقصى عدد أخبار في القسم الواحد |
| `ranking.source_weights` | `youtube: 0.7` | وزن يضرب في نتيجة كل مصدر (الباقي 1.0) |
| `youtube.channels` | 9 قنوات أخبار تقنية (انظر `ntech.yaml`) | قنوات YouTube، كل عنصر `{name, id}` و`id` معرّف القناة (`UC` + 22 حرفًا). عمر الفيديو يُحسب من تاريخ نشره لا من أول ظهوره |

## الفرز بالذكاء الاصطناعي المحلي

عند `ai.enabled: true` يحكم نموذج [Jev-Style 0.8B v3](https://huggingface.co/chaoliangUNSW/Jev-Style-0.8B-Decision-v3-GGUF) على الأخبار المختارة للعدد، فيستبعد غير التقني والإعلانات ويحل محلها غيرها. يعمل على المعالج (نحو بضع ثوانٍ لكل خبر)، ولا يُعاد الحكم على خبر سبق تقييمه. ويطبع البناء عناوين ما استبعده لمراجعة أخطائه.

يلزم مجلد النموذج مع أداة `jev-score` المبنية، ومفسّر Python فيه `tokenizers` و`numpy`. إن غاب أي منها يكتمل البناء بلا فرز. ولا يعمل الفرز في بناء `--offline`، ولا على الأخبار العربية الأصلية.

| المفتاح | الافتراضي | المعنى |
|---|---|---|
| `ai.enabled` | `false` | تشغيل الفرز |
| `ai.jev_dir` | `~/models/jev-v3-gguf` | مجلد النموذج |
| `ai.python` | `python3` | المفسّر الذي يشغّل النموذج |
| `ai.min_tech` | `0.2` | يُستبعد الخبر إن كان احتمال أنه تقني أقل من هذا |
| `ai.max_promo` | `0.7` | يُستبعد الخبر إن بلغ احتمال أنه إعلان هذا الحد (لا ينطبق على مشاريع GitHub) |

## النشر على GitHub Pages

> سير العمل `build` معطّل حاليًا على GitHub، والبناء محلي. لإعادة تفعيله: `gh workflow enable build`.

أنشئ مستودعًا على GitHub، ثم:

```bash
git remote add origin https://github.com/<USER>/<REPO>.git
```

```bash
git push -u origin main
```

في المستودع: **Settings → Pages → Source: GitHub Actions**.

شغّل سير العمل يدويًا مرة واحدة من تبويب **Actions** (اختر build ثم **Run workflow**)، وبعدها يعمل تلقائيًا كل ثلاث ساعات.

## الأرشيف وPDF

كل عدد يومي يُجمَّد في `data/issues/` وينشر صفحة مستقلة تحت `issues/<التاريخ>/`، مع ملف PDF لنفس العدد تولَّد من صفحته عبر Google Chrome بلا واجهة، وروابط الأرشيف والاشتراك RSS في الصفحة الرئيسية.

## الاختبارات

```bash
.venv/bin/pytest -q
```

```bash
.venv/bin/ruff check ntech_builder tests
```
