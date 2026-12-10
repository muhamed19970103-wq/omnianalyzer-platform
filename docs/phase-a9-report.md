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

محمد قرّر في 2026-12-10 إن المراجعين المعتمدين هم **محمد حسين · خبير مثال ب ·
خبير مثال ج**، بشرط حرفي: «خلي اسم الخبير قابل للتعديل»، وقال كمان «مفيش داعي تسألني
عن أسماء تانية، دي القايمة». القرار ده مش بند من ADDENDUM A، فمش داخل في سجل
الاقتباسات فوق، ومتسجّل هنا بلفظه.

اللي اتعمل:

1. **الأسماء بيانات مش كود:** `docs/signoff/reviewers.json` (schema 1) فيه
   `id` ثابت لكل خبير (`reviewer-example-one`، `reviewer-example-two`،
   `reviewer-example-three`)، ومعاه `name_ar`، `name_en`، `active`. تعديل الاسم =
   تعديل `name_ar` في الملف ده، والكود ما بيعرفش أي اسم.
2. **كل سجل مربوط بالمعرّف:** الـ15 سجل فيهم سطر `- **معرّف المراجع:** —` بعد
   `راجعها`. البوابة بترفض أي سجل `reviewed` فيه اسم مكتوب بالكلام في خانة
   المعرّف (`test_a_reviewed_record_that_names_its_reviewer_as_text_is_refused`)،
   وبترفض معرّف مش موجود في القائمة أو `active: false`، وبتشترط إن الاسم
   المطبوع في `راجعها` يكون نفسه اللي المعرّف بيشاور عليه.
3. **مسار تعديل متجرّب:** `tests/test_signoff_reviewers.py` (8 اختبارات) بيضيف
   خبير على نسخة مؤقتة، يقراه، يشيله، ويرفض اسم مكتوب مكان المعرّف. الخطوات
   للمستخدم في `docs/signoff/README.md` §قائمة الخبراء.
4. **بحث عن اسم خبير مكتوب في الكود:** مفيش. اللي موجود أسماء عرض لصاحب
   البرنامج نفسه: `src/omni/ui/widgets/chrome.py:99` (`USER_NAME`)،
   `src/omni/branding/strings/ar.json:480`، `en.json:480`. الاختبار بيفرّق بين
   «محمد حسين» و«محمد حسين شعيد» فما بيعتبرهمش نفس الاسم.

**حدّ معروف:** البرنامج لسه مش بيقرأ `reviewers.json` وقت التشغيل. الملف هو
سطح التعديل النهارده، والاختبارات هي اللي بتقراه. المكان الطبيعي للقراءة
(`config/reviewers.json` أو وحدة في `src/omni/assurance/`) خارج نطاق lane B،
فما اتعملش هنا ومسجّل في «ما لم يُنفَّذ».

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

**جديدة:** `docs/signoff/README.md`، `docs/signoff/index.json`،
`docs/signoff/reviewers.json`، 15 ملف تسجيل، `tests/test_signoff_gate.py`،
`tests/test_signoff_formulas.py`، `tests/test_signoff_reviewers.py`، وهذا التقرير.

## الاختبارات: قبل / بعد

| المجموعة | قبل (`main`) | بعد |
|---|---|---|
| `tests/test_signoff_*.py` | 0 (مافيش ملفات) | **47** (23 + 16 + 8) |

**أحمر قبل / أخضر بعد:** على شجرة `origin/main` قبل إضافة ملفات الاختبار كان
`ERROR: file or directory not found: tests/test_signoff_gate.py`. بعد الإضافة:
`47 passed`. البوابة نفسها اتجرّبت على تسجيل مكسور (بلا اسم مراجع، وبلا جملة
الإخلاء) ورفضته: `test_a_reviewed_record_without_a_name_is_refused` و
`test_a_record_that_drops_the_disclaimer_is_refused`.

## مخرجات الأدوات

```
$ pytest tests/test_signoff_gate.py tests/test_signoff_formulas.py tests/test_signoff_reviewers.py -q
47 passed

$ ruff check tests/test_signoff_gate.py tests/test_signoff_formulas.py tests/test_signoff_reviewers.py
All checks passed!
$ ruff format --check …
22 files already formatted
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
3. **أعداد الاختبارات في النسخة الأولى من التقرير كانت غلط** (22 لبوابة A9 و4
   لـ`test_licensing_key_hygiene.py`). الأعداد المقاسة بالتشغيل: 23 و5، والمجموع
   79 اختبار جديد مش 69، و524 اختبار في الملفات الأحد عشر مش 514. التصحيح هنا
   وفي `docs/phase-a6-report.md`.

## ما لم يُنفَّذ أو لم يُختبر

1. **مافيش مراجعة خبير لأي حزمة.** الأسماء اتحددت في `reviewers.json`، لكن كل
   الحزم لسه `unreviewed`، لأن التوقيع محتاج مراجعة بشرية فعلية للصيغة مش اسم في
   ملف. الاختبار بيفشل أول ما حد يكتب `reviewed` بلا معرّف مراجع صحيح. الاختبار `test_every_record_is_marked_unreviewed_until_a_professional_signs_it`
   بيفشل أول ما حد يكتب `reviewed` بلا اسم.
2. **مفيش ربط بين حالة التسجيل وواجهة المستخدم.** A5 بيطلب إن أي نتيجة من قاعدة
   غير مراجعة تظهر «غير معتمد»؛ الربط ده في `omni.rules`/`omni.ui` ومش في نطاق
   A9 هنا. **لم يُنفَّذ.**
3. **السويت الكاملة: لم تُشغّل** (نفس سبب تقرير A6). اللي اتشغّل: 524 اختبار في
   الملفات الأحد عشر اللي لمسها العمل.
5. **`reviewers.json` مش مقروء من البرنامج وقت التشغيل.** القراءة محتاجة وحدة في
   `src/omni/assurance/` أو `config/`، وده خارج نطاق lane B. **لم يُنفَّذ.**
4. **حزمة `eg-wht`:** صفحة قرار 405/2018 من ناشر ثانوي، والحزمة نفسها معلّمة
   `threshold_verified: false` و`verified: false`. مكتوبة «لم يُتحقق» في التسجيل.
