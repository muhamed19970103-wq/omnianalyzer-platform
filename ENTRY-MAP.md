# خريطة التوصيل: الشاشة → القدرة → الأثر الظاهر

لكل شاشة في `ui/`، القدرة من الـ54 اللي المفروض تنادي عليها، وإيه اللي هيبان للمستخدم لما تناديها.
العمود الأخير بيقول الشاشة بتعمل إيه دلوقتي، عشان الفرق يبان.

## الطريقة (سطرين للباني)

```python
from omni.viz import entry as viz_entry
from omni.datasci import entry as datasci_entry

viz = viz_entry.register()      # أو مرّر السجل بتاعك: viz_entry.register(my_registry)
viz["viz.aggregate.bin2d"](connection, "x", "y", bins=(160, 120))
```

مفيش ملف مشترك، ومفيش تعديل على `__init__.py`: التجميع بيتم بعمل import لـ`omni.<package>.entry` لكل حزمة عندها واحد، وبعدين `register(registry)`.

## الجدول

| الشاشة | القدرة | الأثر الظاهر للمستخدم | الشاشة بتعمل إيه دلوقتي |
| --- | --- | --- | --- |
| **home** — `ui/shell/home.py::HomeScreen` (شريط `KpiStrip`) | `viz.design_style.thousands` | أرقام الكروت تظهر مجمّعة (1,234,567) بلا `1e+07` ولا انزياح | الشل بيبعت النص جاهز، مفيش تنسيق رقم |
| | `viz.shaping.format_number` | المبالغ بخانتين عشريتين، أرقام لاتينية، وناقص عادي مش شرطة طويلة | نفس الشيء |
| **import** — `ui/shell/import_screen.py::ImportScreen` | `viz.shaping.format_number` | خلايا المعاينة الرقمية تظهر بنفس شكل التصدير (المبلغ 1,234.50) قبل ما الجدول يتعمل | المعاينة بتعرض الخام كما هو |
| | — (لا قدرة من الـ54) | بوابة التحقق (رفض الفاصل الغلط/الخلية النص في عمود فلوس) احتياجها في `validation`، برّه الحزمتين | الشاشة مسار + معاينة + زر تحميل |
| **review** — `ui/review.py::find_review_items` + `ui/grid.py` | `viz.engine_bridge.measured_number` | الخلية تتعرض بنفس الـ`Decimal` اللي المحرك حسبه؛ الـ`float` بيترفض بدل ما يتقرّب بصمت | الطابور بيقرأ `raw_value` ويحكم على الفراغ بس |
| | `viz.shaping.format_number` | المبلغ في طابور المراجعة بخانتين وناقص عادي | مفيش تنسيق |
| | `viz.aggregate.identifier` (مستخدمة فعلاً في `ui/grid.py:43`) | أسماء الأعمدة تعدّي على بوابة العمود الآمن قبل أي SQL | شغالة |
| **analysis** — `ui/shell/dashboard.py::DashboardScreen` (عنصر "analysis" في الشل) | `viz.crossfilter.CrossFilterEngine` | كل ودجات الشاشة من شريحة واحدة مفلترة: الأرقام على الشاشة بتوصف نفس الصفوف | `series()` و`totals()` كل واحد بيضرب استعلام لوحده |
| | `viz.categories.cap_categories` + `viz.categories.other_label` | بدل ما الأعمدة بعد الحد تختفي في صمت: صف "الباقي (N فئة)" ومجموعه الحقيقي | `LIMIT MAX_BARS` بيقص الباقي بلا إعلان |
| | `viz.aggregate.bin2d` | لو المحور رقمي: خريطة كثافة بدل ٣٠ عمود على عمود أرقام مستندات | مفيش مسار تجميع ثنائي |
| | `viz.shaping.integrity_label` | سطر تحت الشكل: "مجمَّع: …" أو "اختزال LTTB: 10,000,000 → 2,000 نقطة" | مفيش سطر نزاهة |
| | `viz.lint.assert_clean` | محور مقطوع على عمود = رفض برسالة، مش رسم بيكبّر الفرق | مفيش فحص قبل الرسم |
| | `viz.design_style.for_mode` + `viz.palettes.categorical` | الألوان من توكِنز التصميم، مش ألوان محلية | `BarChart` بيرسم بألوان الشاشة |
| | `viz.design_style.thousands` | تكات المحور مجمّعة | `grid_values()` بيرجع أرقام خام |
| | `viz.engine_bridge.measured_number` | الكروت الثلاثة (الإجمالي/الصفوف/المتوسط) بالـ`Decimal` مش `float` | `totals()` بيرجع `float` |
| | `viz.cache.AggregateCache` + `viz.cache.CachedDashboard` | نفس الفلتر تاني = رجوع من الكاش بدل مسح جديد، والزمن معلَن | كل refresh بيعيد الاستعلام |
| **dashboard** — `ui/views/dashboards.py::DashboardsScreen` | `viz.templates.required_columns` + `viz.templates.build` | البطاقة تقول الأعمدة المطلوبة قبل ما تبني، والبناء من عقد الداتاسِت | البناء موجود، والاستيراد مباشر من الموديول |
| | `viz.render.render` | الرسم (مستخدَم فعلاً بـimport مباشر → يتحول للـentry) | `from omni.viz.render import render` |
| | `viz.export.export_dashboard_html` / `export_dashboard_svg` / `export_dashboard_pptx` | زر التصدير يطلّع صفحة RTL كاملة أو سلايدات، مش صورة واحدة | `export_current` بيصدّر صورة |
| | `viz.dashboard.Dashboard` (`content_hash`) | هوية الداشبورد في التصدير والبروفينانس | مفيش كائن داشبورد كامل |
| | `viz.lint.lint` | تحذيرات قبل الرسم بدل ما تكتشفها العين | مفيش |
| | `viz.crossfilter.CrossFilterEngine` | فلاتر حية على نفس الشريحة | الفلترة محلية |
| **designer** — `ui/designer.py` | `viz.render.render` + `viz.lint.assert_clean` | نفس الرسم، بس مع بوابة النزاهة | بيستدعي `render` و`RenderError` مباشرة |
| | `viz.shaping.shape` / `has_arabic` | عنوان عربي يعدي كما هو، والنص المشكّل مسبقاً بيترفض | مفيش بوابة نص |
| | `viz.aggregate.downsample_series` | سلسلة طويلة تتختصر مع إعلان الاختزال | مفيش |
| **templates gallery** — `ui/shell/templates_gallery.py` | `viz.templates.required_columns` | البطاقة تقول إيه الأعمدة الناقصة قبل البناء | بتبني وبس |

## اللي مش محتاج توصيل

- `datasci.*` (١٤ قدرة: الفصل الزمني، المقاييس، الأهمية، سجلات التجارب، فحص التسريب): مكانها شاشة تحليل النموذج/التجارب، ومالهاش شاشة قائمة اليوم. لو الباني عايز يبدأ بواحدة: `datasci.leakage.check` مع `datasci.explain.table` في تقرير أي تجربة — التانية بتطلّع جدول markdown جاهز للتصدير.
- `viz.plugin_charts.*`: بتفضل فاضية لحد ما يتحمّل سجل بلجنز؛ مفيش شاشة تنادي عليها قبل كده.
- `viz.aggregate.register_parquet` / `count_rows` / `scalar` / `identifier`: أدوات الطريق اللي الشاشات بتستعملها جوه، مش أزرار للمستخدم.

## الاختبارات اللي بتحمي كل ده

- `tests/test_viz_entry.py` (٤٩) و`tests/test_datasci_entry.py` (٢١): كل قدرة بتتنادى من برّه الحزمة عن طريق `entry.register()` بس.
- `tests/test_viz_aggregate_10m.py` (٣): بوابات نسبة على ١٠ مليون نقطة.
- اختبار الإغلاق بيفشل لو دالة عامة في الحزمة مش مكشوفة، أو لو entry بينادي حاجة مش موجودة.
