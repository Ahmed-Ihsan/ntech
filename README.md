# NTech

## ما هو NTech

مجلة تقنية عربية تُبنى تلقائيًا من مصادر مفتوحة (GitHub، Hacker News، Reddit، arXiv، Product Hunt، YouTube وغيرها): تُجمع أحدث التقارير، وتُترجم إلى العربية، ثم تُصنّف حسب «زخم» انتشارها، وتُنشر موقعًا ثابتًا على GitHub Pages مع أرشيف يومي وملفات PDF.

## كيف يعمل

في كل ثلاث ساعات يجري خط إنتاج واحد: **جمع** العناصر من المصادر ← **فلترتها** (حد أدنى للنتيجة التحريرية وعمر أقصى وقائمة حجب) ← **ترجمتها** إلى العربية ← قياس **الزخم** من سجل الأيام السابقة (مسار، تسارع، شرارة) ← تجميع **عدد** يومي بأقسام (ذكاء اصطناعي، أمن رقمي، ويب…) ← **موقع**: توليد HTML وRSS وPDF في مجلد `site/` ونشرها على GitHub Pages؛ وإن قلّت العناصر عن الحد الأدنى يُجهض البناء ويبقى الموقع السابق كما هو.

## التشغيل المحلي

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
| `build.sources` | `github, hackernews, reddit, arxiv, producthunt, devto, lobsters, medium, youtube` | قائمة المصادر التي تُجمع منها العناصر |
| `build.limit_per_source` | `30` | أقصى عدد عناصر تُجمع من كل مصدر |
| `build.limit_per_feed` | `8` | أقصى عدد عناصر تُجمع من كل تغذية RSS من قائمة `feeds` |
| `feeds` | 18 تغذية (انظر `ntech.yaml`) | قائمة تغذيات RSS تملكها المجلة، كل عنصر فيها `{name, url, lang?}` و`lang` الافتراضي `en` ولا يقبل إلا `en` أو `ar` |
| `build.min_items` | `25` | الحد الأدنى للعناصر بعد الفلترة؛ أقل منه يُجهض البناء (رمز الخروج 1) |
| `build.translate` | `true` | ترجمة العناوين والملخصات إلى العربية (مع تخزين مؤقت في `data/`) |
| `filters.min_score` | `20` | الحد الأدنى للنتيجة التحريرية (مئين العنصر داخل مصدره × وزن المصدر) |
| `filters.max_age_hours` | `72` | أقصى عمر للعنصر بالساعات منذ أول ظهور |
| `filters.blocklist.words` | `[]` | كلمات يستبعد وجودها في العنوان أو الملخص |
| `filters.blocklist.domains` | `[]` | نطاقات تُستبعد روابطها |
| `ranking.source_weights` | `youtube: 0.7` | وزن يضرب في نتيجة كل مصدر (الباقي 1.0) |

## النشر على GitHub Pages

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
