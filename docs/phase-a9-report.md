# تقرير المرحلة A9 — بوابات توقيع الخبراء

- **الفرع:** `lane-b-a6-a9` (متفرّع من `main` عند `c3b1954`)
- **التاريخ:** 2026-12-10
- **البند:** ADDENDUM A — A9

> A9) DOMAIN-EXPERT SIGN-OFF GATES
> - docs/signoff/: for every audit, tax, and sampling pack, a file listing the
>   formula or procedure used, its reference, and its status (unreviewed /
>   reviewed by <name> on <date>).
> - Tests must show that the code equals the chosen formula, and must state
>   explicitly that this does NOT prove the formula itself is correct. Use an
>   independent reference for each formula (a published reference or a second
>   implementation). If unsure, say so.

## سجل البنود

| ID | الاقتباس الحرفي | الملف | الاختبار | الرقم المقاس |
|---|---|---|---|---|
| A9-1 | «for every audit, tax, and sampling pack, a file listing the formula or procedure used» | `docs/signoff/*.md` (15 ملف) + `docs/signoff/index.json` | `tests/test_signoff_gate.py` | 23 اختبار |
| A9-2 | «its reference, and its status (unreviewed / reviewed by <name> on <date>)» | كل ملف فيه `الحالة` و`راجعها` و`معرّف المراجع` و`تاريخ المراجعة` | `test_every_pack_has_a_complete_record`, `test_a_reviewed_record_without_a_name_is_refused`, `test_a_reviewed_record_that_names_its_reviewer_as_text_is_refused` | 15 + 2 |
| A9-3 | «Tests must show that the code equals the chosen formula» | `tests/test_signoff_formulas.py` | نفسه | 16 اختبار |
| A9-4 | «must state explicitly that this does NOT prove the formula itself is correct» | جملة ثابتة في كل ملف تسجيل | `test_a_record_that_drops_the_disclaimer_is_refused` | 1 |
| A9-5 | «Use an independent reference for each formula (a published reference or a second implementation). If unsure, say so.» | `docs/sources/aicpa-mus-appendix-c.txt` + تنفيذ ثانٍ لكل صيغة | `tests/test_signoff_formulas.py` | 12 صيغة |

## قرار المستخدم: أسماء الخبراء (مش بند من ADDENDUM A)

محمد قرّر في 2026-12-10 إن المراجعين المعتمدين هما **التلات أشخاص اللي أدّى
أسماءهم**، بشرط حرفي: «خلي اسم الخبير قابل للتعديل»، وقال كمان «مفيش داعي تسألني
عن أسماء تانية، دي القايمة». القرار ده مش بند من ADDENDUM A، فمش داخل في سجل
الاقتباسات فوق، ومتسجّل هنا بلفظه.

محمد مش مبرمج، وقالها بنفسه؛ فسطح التعديل لازم يكون جوّه البرنامج، مش ملف
وإلا أمر في الطرفية. اللي اتعمل على تلات طبقات، ومصدر واحد بس:

**١. القارئ والحافظ: `src/omni/assurance/reviewers.py`**
`Reviewer` و`ReviewerList` (معرّف ثابت + اسم + حالة نشاط)، و`load_reviewers` /
`save_reviewers`. الحفظ ذرّي: ملف مؤقت في نفس المجلد ثم `Path.replace`، فلو
الكتابة اتقطعت الملف القديم يفضل صالح. التحقق بيرفض: معرّفًا مش على صيغة
`reviewer-…`، معرّفًا مكررًا، اسمًا أقصر من حرفين، `active` مش منطقي، ونسخة ملف
أعلى من `1`. كل خطأ بيسمّي القيمة الغلط.

**٢. الشاشة: `src/omni/ui/shell/reviewers_screen.py`**
`ReviewersScreen`: جدول (المعرّف، الاسم، الاسم بالإنجليزية، نشط)، خانة «اسم
الخبير الجديد» + زرار «إضافة خبير»، تعديل الاسم في مكانه، ومفتاح إيقاف. كل تعديل
بيتحفظ في `config/reviewers.json` في لحظته، والسطر الأخير بيقول اتحفظ فين. المعرّف
ما بيتغيّرش من الشاشة أبدًا. نصوصها كلها من كتالوج `omni.branding` (مفاتيح
`shell.reviewers.*` في `ar.json` و`en.json`)، لأن `tests/test_i18n.py` بيمنع أي
نص عربي مكتوب في وحدة شل.

**٣. البوابة: `tests/test_signoff_gate.py`**
بتقرا القائمة عن طريق `load_reviewers()` نفسه — نفس الملف اللي الشاشة بتكتب فيه،
وقت الفحص مش وقت التحميل. أي سجل `reviewed`: المعرّف لازم يكون موجودًا ونشطًا،
والاسم المطبوع في `راجعها` لازم يكون نفسه `name_ar` بتاع المعرّف. اسم مكتوب كلامًا
حرًا في خانة المعرّف بيترفض.

**المصدر الواحد:** `config/reviewers.json` (النسخة المسلَّمة). ملف
`docs/signoff/reviewers.json` اللي كان في الجولة الأولى اتشال، عشان مايبقاش فيه
نسختين تتفرّقوا.

**فين بيتحفظ للمستخدم:** `shipped_path()` هي النسخة اللي بتتسلّم مع البرنامج
(`config/reviewers.json` في الشجرة، أو `omni/config/reviewers.json` جوه wheel)،
و`user_path()` هي ملف المستخدم في مجلد الحالة اللي بيحفظ الترخيص كمان
(`%LOCALAPPDATA%\OmniAnalyzer` على ويندوز، و`OMNI_STATE_DIR` بيغيّره). القراءة
بتفضّل ملف المستخدم لو موجود، وإلا النسخة المسلَّمة — فأول تعديل بيكتب نسخة
المستخدم، والترقية بعدها ما بتمسحهاش.

**التغليف:** `pyproject.toml` كان `packages = ["src/omni"]` بس، فـ`config/` ما
كانش بيدخل الـwheel. اتضاف `force-include = { "config" = "omni/config" }` لهدف
الـwheel، و`"config"` لقائمة الـsdist.

**عيب اتصلح بعد الدمج:** النسخة اللي على `main` كان فيها الـ`force-include` وتعليق
بيقول إن `shipped_path` بيقرا من `omni/config`، **والدالة نفسها مش موجودة**:
`default_path()` كانت لسه `parents[3]/config/reviewers.json`. يعني أي تثبيت من
wheel ما بيلاقيش الملف، والحفظ كان بيحاول يكتب جوه مجلد التثبيت — وده غير قابل
للكتابة لمستخدم عادي على ويندوز (`Program Files`). اتصلح: `shipped_path()` بتقرا
من الشجرة أو من `omni/config`، و`user_path()` بتكتب في مجلد الحالة، و`default_path()`
بتفضّل ملف المستخدم لو موجود، والحفظ الافتراضي رايح لـ`user_path()`.

**إثبات بالـwheel (مش بالكلام):** `uv build --wheel`، فككت الـwheel، وشغّلت من
التثبيت المستخرَج: `shipped_path()` رجّع `omni/config/reviewers.json` (موجود)،
`load_reviewers()` رجّع التلات أسماء، و`save_reviewers()` كتب في
`$OMNI_STATE_DIR/reviewers.json`، والنسخة المسلَّمة ما اتغيّرتش.

**أحمر قبل على `main`:** نفس ملفَّي الاختبار مع كود `main` بيفشلوا عند الجمع:
`ImportError: cannot import name 'FILE_NAME' from 'omni.assurance.reviewers'`.
بعد التغيير: `tests/test_signoff_*.py` = **73 passed**.

**الملف اللي البرنامج بيقراه اليوم:**

```json
{"schema": 1, "reviewers": [
  {"id": "reviewer-example-one",
      "name_ar": "خبير مثال أ",
      "name_en": "Example reviewer A", "active": false},
  {"id": "reviewer-example-two",
      "name_ar": "خبير مثال ب",
      "name_en": "Example reviewer B", "active": false},
  {"id": "reviewer-example-three",
      "name_ar": "خبير مثال ج",
      "name_en": "Example reviewer C", "active": false}]}
```

**بحث عن اسم خبير مكتوب في الكود:** مفيش. اللي موجود أسماء عرض لصاحب البرنامج
نفسه: `src/omni/ui/widgets/chrome.py:99` (`USER_NAME = "محمد حسين شعيد"`)،
`src/omni/branding/strings/ar.json` و`en.json`. الاختبار بيفرّق بين اسم صاحب البرنامج
و«محمد حسين شعيد» (الاسم لازم يقف بنفسه، مش بداية اسم أطول).

## الحزم المغطّاة (15)

| النوع | الحزم |
|---|---|
| تدقيق (10) | benford، sequence، roundness، journal، threeway، aging، vendors، sod، workingpaper، holidays |
| معاينة (3) | mus، attributes، projection |
| ضريبة (2) | eg-vat (الإصدار 2026.2.9)، eg-wht (الإصدار 2026.2.5) |

كلها **`unreviewed`**، ومافيش حزمة واحدة موقّعة من خبير لحد الآن. `docs/signoff/index.json`
هو المصدر الوحيد للقائمة، وفيه `not_packs` بسبب مكتوب لكل وحدة في
`src/omni/assurance/` مش حزمة (`engine`, `config`, `corpus`, `reproduce`, `__init__`).

## الملفات

**جديدة:** `docs/signoff/README.md`، `docs/signoff/index.json`، 15 ملف تسجيل،
`config/reviewers.json`، `src/omni/assurance/reviewers.py`،
`src/omni/ui/shell/reviewers_screen.py`، `tests/test_signoff_gate.py`،
`tests/test_signoff_formulas.py`، `tests/test_signoff_reviewers.py`،
`tests/test_signoff_screen.py`، وهذا التقرير.

**معدّلة:** `docs/signoff/*.md` (سطر `معرّف المراجع` في الـ15)،
`src/omni/branding/strings/ar.json` و`en.json` (مفاتيح `shell.reviewers.*`)،
`docs/signoff/index.json` (`reviewers.py` في `not_packs`).

**متشال:** `docs/signoff/reviewers.json` — القائمة بقت في `config/reviewers.json`
بس، عشان مايبقاش مصدرين.

## الاختبارات: قبل / بعد

| المجموعة | قبل (`main`) | بعد |
|---|---|---|
| `tests/test_signoff_*.py` | 0 (مافيش ملفات) | **73** (بوابة + صيغ + خبراء + 8 شاشة، على `8f858f5`) |
| الملفات الإتناشر اللي لمسها A6 وA9 | 443 | **541** |

**أحمر قبل / أخضر بعد:** على شجرة `origin/main` قبل إضافة ملفات الاختبار كان
`ERROR: file or directory not found: tests/test_signoff_gate.py`. وعلى الـcommit
اللي قبله (`979a812`) مع نفس الملفات التلاتة:
`ERROR tests/test_signoff_reviewers.py` و`ERROR tests/test_signoff_screen.py`
و`ERROR tests/test_signoff_gate.py` عند الجمع — مافيش `omni.assurance.reviewers`
ومافيش `config/reviewers.json`. بعد الإضافة: `62 passed`. البوابة نفسها اتجرّبت
على تسجيل مكسور (بلا اسم مراجع، وبلا جملة الإخلاء، وباسم مكتوب في خانة المعرّف،
وبمراجع موقوف) ورفضته كلها.

## مخرجات الأدوات

```
$ pytest tests/test_signoff_*.py -q
62 passed

$ pytest tests/test_plugins_sandbox.py tests/test_plugins_registry.py tests/test_plugins_extensions.py \
    tests/test_licensing.py tests/test_architecture.py tests/test_plugin_isolation.py \
    tests/test_licensing_revocation.py tests/test_licensing_key_hygiene.py \
    tests/test_signoff_gate.py tests/test_signoff_formulas.py \
    tests/test_signoff_reviewers.py tests/test_signoff_screen.py -q
541 passed in 11.64s

$ ruff check src/omni/assurance/reviewers.py src/omni/ui/shell/reviewers_screen.py \
    tests/test_signoff_gate.py tests/test_signoff_reviewers.py tests/test_signoff_screen.py
All checks passed!
$ ruff format --check … (نفس الملفات)
5 files already formatted

$ mypy src/omni/assurance/reviewers.py src/omni/ui/shell/reviewers_screen.py
Found 90 errors in 23 files  # كلها في وحدات ui قديمة بيجرّها الاستيراد، مفيش خطأ في الملفين الجديدين
$ mypy src/omni/plugins/ src/omni/licensing/
Found 1 error in 1 file  # قائم قبل العمل، في src/omni/core/licence.py
```

## المراجع المستقلة المستخدمة

| الصيغة | المرجع | الحالة |
|---|---|---|
| تكرار بنفورد (رقم أول وثاني) | تنفيذ ثانٍ بـ`math.log10` | محقق |
| معاملات MUS | `docs/sources/aicpa-mus-appendix-c.txt` (Table C-2، صف 0.00) | محقق، والملف منسوخ من الشبكة لا من الكتاب المطبوع |
| حد Stringer | حساب يدوي بنفس المعاملات | محقق |
| Clopper-Pearson | مجموع ثنائي الحدين بـ`math.comb` + الصيغة المغلقة عند صفر أخطاء | محقق |
| إسقاط الطبقات | حساب يدوي لطبقة واحدة | محقق |
| القيد غير المتوازن | جمع `Decimal` مستقل | محقق |
| المطابقة الثلاثية | شرطا السماحية 1% و2% | محقق |
| التسلسل، الاستدارة، الأعمار، الموردون، فصل المهام، أوراق العمل | تنفيذ ثانٍ مستقل | محقق، والإجراء داخلي مفيش معيار خارجي |
| نطاقات Nigrini لـ`MAD` | — | **لم يُتحقق** (الكود نفسه بيسجّل إنها قيم منقولة) |
| مرجع Clopper & Pearson 1934 | — | **لم يُتحقق** من النص الأصلي |
| المطابقة الثلاثية كإجراء معياري | — | **لم يُتحقق** من نص معيار |

## فروق اكتُشفت أثناء العمل

1. **`docs/audit-model.md` §6:** بيذكر «صفر خطأ في 60: Clopper-Pearson 0.048719»،
   والكود والتنفيذ المستقل الاتنين بيطلّعوا **0.048703** (الفرق 1.6e-5). الرقم في
   الوثيقة هو المختلف، مش الكود. الوثيقة مش في نطاقي، فالفارق متسجّل هنا ومرفوع
   للتصحيح.

   **تصحيح المنسّق (10 ديسمبر 2026):** الفحص الموسّع طلّع إن الغلط أكبر من رقم
   واحد، والتصحيح اتنفّذ في `docs/audit-model.md` §6 و`docs/00-phase8-report.md`
   جدول 5.4 (كوميت `f279ca2`):
   - صفر خطأ في 60: بواسون **0.049929** مش 0.049930 (فرق تقريب في الخانة السادسة).
   - 3 أخطاء في 100: بواسون **0.077537** مش 0.075306، والفرق عن Clopper-Pearson
     **18 نقطة أساس** مش 4.
   - **الأهم:** الوثيقة كانت بتقول إن Clopper-Pearson أعلى في حالة الـ3 أخطاء،
     وده غلط. في 12 حالة محسوبة (k=0,1,3 عند n=60,100,250,1000) بواسون أعلى
     **في كلها**، والفرق بيضيق مع كبر العينة (12.3 نقطة أساس عند n=60 وk=0،
     وأقل من نقطة أساس عند n=1000). جملة «الاتجاه ليس واحدًا» اتشالت.
   - التحقق بطريقتين مستقلتين: بسط دالة التوزيع ذي الحدين بـ`math.comb` خارج كود
     المشروع، وحل `P(X ≤ k) = 0.05` لبواسون؛ ومعامل بواسون الناتج (3.00 و4.75
     و7.76) مطابق للجدول المنشور في `docs/sources/`.
   - **حارس جديد:** `tests/test_sampling_attribute_bound.py` (8 اختبارات) بيقارن
     `attribute_upper_limit` بالحساب المستقل على شبكة حالات، ويتحقق إن المعاملات
     المنشورة حلول للمعادلة مش أرقام منسوخة. أحمر قبل: تخريب نداء الدالة مؤقتًا
     (`errors + 1` → `errors + 2`) طلّع
     `assert 0.07542203200864606 == 0.04870291331009752 ± 1.0e-06`؛ وبعد الرجوع
     8 passed.
2. **`docs/audit-model.md` §6** بيقول إن فرق الجدول «تقريب لخانتين لأعلى»،
   والاختبار بقى بيتحقق من ده بالضبط (`ceil(root × 100) / 100`) بدل تسامح عشوائي.
3. **`tests/test_i18n.py` بيمنع أي نص عربي مكتوب في وحدة شل**، فأي شاشة جديدة لازم
   تاخد نصوصها من `omni.branding.catalog`. الشاشة الجديدة بتستخدم
   `shell.reviewers.*` في `ar.json` و`en.json`؛ الاختبار كان أحمر قبل إضافة
   المفاتيح وبيقفل الباب على أي شاشة تكتب نصًا في الكود.
4. **`tests/test_signoff_gate.py::test_every_audit_pack_module_is_either_signed_off_or_named_as_not_a_pack`**
   بيفرض إن كل وحدة في `src/omni/assurance/` تكون حزمة موقّعة أو مذكورة في
   `not_packs` بـ`docs/signoff/index.json`. `reviewers.py` اتضاف بـ`not_packs` وسبب
   مكتوب: بيانات تُقرأ وتُحفظ، مافيهاش صيغة تدقيق.
5. **أعداد الاختبارات في النسخة الأولى من التقرير كانت غلط** (22 لبوابة A9 و4
   لـ`test_licensing_key_hygiene.py`). الأعداد المقاسة بالتشغيل: 23 و5، والمجموع
   79 اختبار جديد مش 69، و524 اختبار في الملفات الأحد عشر مش 514. التصحيح هنا
   وفي `docs/phase-a6-report.md`.

## حالة الاعتماد في الواجهة (A5): القارئ والسطر

**اللي كان:** المحرك بيحسب `approval_flag`، واللوحة بترسمه، والتقرير بيعرف يطبعه —
**بس مفيش حاجة بتنادي `show_rules` ولا `show_pack`، ومفيش نداء لـ`evaluate_packs`
في `src` خالص.** يعني الوسم كان قطعة شغالة بسلك مقطوع.

**اللي اتعمل:** `src/omni/assurance/signoff.py` — قارئ تسجيلات المراجعة وقت
التشغيل، بنفس محلّل البوابة (`docs/signoff/*.md`، نفس الحقول). بيفضّل مجلد الشجرة،
وبيرجع لـ`omni/signoff` جوه الحزمة لو الشجرة مش موجودة. تسجيل ناقص أو مش مقروء =
«غير مراجَع»، لأن الأصل إن الرقم ما يتعتمدش على مراجعة مش مثبتة.

**على الشاشات:** سطر هادي جنب الأرقام، بنفس لغة التحذيرات الموجودة، مش بانر أحمر:
«قواعد الحزمة لسه ما اتراجعتش من خبير — راجعها قبل ما تعتمد الرقم»
(`shell.signoff.unreviewed`). بيظهر في `month_end_screen` على كارت الإهلاك
(`audit-depreciation`) وكارت الاستحقاقات (`audit-accruals`)، وفي `assurance_screen`
على كارت ض.ق.م (`tax-eg-vat`). وبيختفي لوحده أول ما التسجيل يبقى `reviewed`.

**مش من الحزمة، لأن ده كان هيبقى إنذار كداب:** الأرقام دي بتتحسب في الكود
(`fiscal/vat.py`، `assurance/depreciation.py`، `assurance/accruals.py`) و**مفيش حزمة
واحدة من الـ17 اللي في `config/packs/` بتغذّي الشاشتين**. فالحالة بتتقرا من سجل
A9، وهو اللي بيقول مين راجع الصيغة.

**التغليف:** `pyproject.toml` بقى `force-include = { "config" = "omni/config",
"docs/signoff" = "omni/signoff" }`. اتأكدت ببناء wheel: 22 ملف تسجيل جوه الحزمة،
والقارئ من تثبيت مستخرَج بيرجّع 20 تسجيل و`root()` = `omni/signoff`.

**الاختبارات (8 في `tests/test_signoff_surface.py`):** القارئ (تسجيل ناقص =
غير مراجَع، تسجيل موقّع = مراجَع، حالة غير معروفة = مرفوضة)، ومن مدخل المستخدم:
حمّل سجل أصول CSV على شاشة الإهلاك والسطر ظهر بنصه، ووقّع التسجيل والسطر اختفى،
وكارت ض.ق.م فيه السطر. مش كائن مصنوع بالإيد.

## معرّفات الخبراء: محايدة، والقديم بيتحوّل

النسخة المسلَّمة كانت بتحمل معرّفات `reviewer-example-one/two/three`، وده بيخلي
ورقة التوقيع تقول `reviewer-example-one` حتى بعد ما الاسم يتكتب. المعرّفات بقت
`reviewer-1/2/3` — **الأسماء والحالة ما اتلمسوش** (التلاتة لسه «خبير مثال أ/ب/ج»
و`active: false`، والاسم الحقيقي بيتكتب من شاشة الخبراء).

**التوافق للخلف:** `LEGACY_IDS` في `omni.assurance.reviewers` بتحوّل القديم لبديله
في تلات نقط: عند قراءة الملف (الملف القديم بيتحمّل بالمعرّفات الجديدة والاسم
والحالة زي ما هما)، عند الحفظ (الملف بيتحوّل مرة واحدة)، وعند البحث (`get`/`require`)
— فتسجيل قديم مكتوب فيه `reviewer-example-one` بيفضل بيشاور على نفس الخبير،
والبوابة بتقبله. **عيب اتصلح في نفس الشغل:** `with_renamed` و`with_active` كانوا
بيعدّوا المعرّف القديم من غير تحويل، فالتعديل كان بيعدّي من غير أثر (no-op) — بقوا
بيحوّلوا الأول، وفيه اختبار بيمسكها.

**الإثبات (من تثبيت مستخرَج من wheel):** ملف حالة فيه `reviewer-example-one/two`
بالأسماء الحقيقية اتحمّل، وطلع `reviewer-1` (محمد حسين، نشط) و`reviewer-2`
(سامح شعبان، موقوف)، والمعرّف القديم رجع `reviewer-1`، والحفظ كتب الملف بالمعرّفات
الجديدة. الاختبارات: `tests/test_signoff_reviewers.py` **22**، والعائلة كلها **74**.

## مؤجَّل بوعي: تحذير الاعتماد على التقارير

**(ب) من طلب المنسّق: مؤجَّل.** `build_from_table` مافيهاش كلمة `approval`،
و`build_report` بتاخد `unreviewed_packs` ومحدش بيمرّرها. تحذير «قواعد غير مراجعة»
على تقرير ما استخدمش ولا قاعدة = نفس الإنذار الكداب، بس على ورقة بتخرج من الشركة.
التحذير بيبقى صادق لما التقرير يعرف يقول «الأرقام دي اتبنت على قاعدة X» — وده
تقييم القواعد على الجدول (البند ج)، ولسه محتاج قرار منتج: أنهي حزم على أنهي أعمدة.
الترتيب الصح: (ج) الأول، وبعده (ب) بيبقى له معنى.

## أرقام الاعتماد (منتج)

| الحالة | العدد |
|---|---|
| تسجيلات في `docs/signoff/` | **20** |
| `reviewed` | **0** |
| `unreviewed` | **20** |
| حزم في `config/packs/` بـ`review_required: true` و`reviewed_by: null` | **17 من 17** |

الـ20 كلهم غير مراجَعين: `audit-accruals`, `audit-aging`, `audit-benford`,
`audit-depreciation`, `audit-holidays`, `audit-journal`, `audit-roundness`,
`audit-sequence`, `audit-sod`, `audit-threeway`, `audit-vendors`,
`audit-workingpaper`, `sampling-attributes`, `sampling-mus`, `sampling-projection`,
`tax-eg-accounting`, `tax-eg-income`, `tax-eg-income-91`, `tax-eg-vat`, `tax-eg-wht`.

## ما لم يُنفَّذ أو لم يُختبر

1. **مافيش مراجعة خبير لأي حزمة.** الأسماء اتحددت في `config/reviewers.json`، لكن
   كل الحزم لسه `unreviewed`، لأن التوقيع محتاج مراجعة بشرية فعلية للصيغة مش اسم
   في ملف. الاختبار بيفشل أول ما حد يكتب `reviewed` بلا معرّف مراجع صحيح.
2. **الشاشة مركّبة في الشل** — `controller.py` سطر 226 (`tabs.addTab(self.reviewers, …)`)
   و`b_shell.py` سطر 61 في قائمة التنقّل. كانت مرة من غير مدخل، فبقى ليها 3 اختبارات
   في `tests/test_signoff_screen.py` بتمنع رجوعها: التاب موجود بالعنوان، والضغط عليه
   بيفتح شاشة الخبراء وفيها التلات أسماء، وعنصر التنقّل الجانبي بيوصل لنفس التاب.
   التجميل والتفاصيل البصرية لوكيل الواجهة.
3. **مفيش ربط بين حالة التسجيل وواجهة المستخدم.** A5 بيطلب إن أي نتيجة من قاعدة
   غير مراجعة تظهر «غير معتمد»؛ الربط ده في `omni.rules`/`omni.ui` ومش في نطاق
   A9 هنا. **لم يُنفَّذ.**
4. **السويت الكاملة: لم تُشغّل** (نفس سبب تقرير A6). اللي اتشغّل: 541 اختبار في
   الملفات الإتناشر اللي لمسها العمل، و561 مع `tests/test_i18n.py`.
5. **حزمة `eg-wht`:** صفحة قرار 405/2018 من ناشر ثانوي، والحزمة نفسها معلّمة
   `threshold_verified: false` و`verified: false`. مكتوبة «لم يُتحقق» في التسجيل.
