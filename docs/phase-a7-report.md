# تقرير المرحلة A7 — الثغرات في المواصفة (RBAC، الخصوصية والاحتفاظ، تقرير التراخيص، المساعد المحلي)

- **اللين:** C
- **الفرع:** `lane-c-a5-a7` (مبني على `main` = `c3b1954`)
- **المرجع الحرفي:** `omni-prompt-21-addendum-a-verbatim.txt` (ADDENDUM A)، قسم `A7) GAPS IN THE ORIGINAL SPEC`
- **التاريخ:** 2026-12-10

## 1. سجل البنود (ID + اقتباس حرفي + الحالة + الدليل)

| ID | الاقتباس الحرفي | الحالة | الدليل |
| --- | --- | --- | --- |
| A7-01 | «RBAC in a local app: write an ADR stating who enforces it and what it actually protects.» | **منفَّذ (مسودة ADR)** | `docs/adr/0008-rbac-local-app.md`: من يفرضه = عملية البرنامج عبر `AccessControl.require`؛ ما يحميه = الخطأ غير المقصود، فصل المهام، الإسناد في سجل التدقيق؛ ما لا يحميه مذكور صراحةً |
| A7-02 | «If it cannot be enforced locally, call it "workflow organization", not "security".» | **قرار مكتوب، واللفظ في الكود لم يُغيَّر** | القرار في ADR-0008 §القرار 1. لا نص واجهة ولا توثيق يقول «تنظيم عمل» بعد، ولا اختبار يثبت اللفظ |
| A7-03 | «Privacy: PII handling …» | **موجود من قبل + موثَّق** | `src/omni/security/pii.py` (5 أنواع، Luhn/تاريخ ميلاد/mod-97)، `tests/test_security_pii.py`، وADR-0009 §1 |
| A7-04 | «… retention periods …» | **مقرَّرة كسلوك منتج، والمدة القانونية «لم يُتحقق»** | ADR-0009 §2: جدول 5 أصناف بافتراضياتها. لا رقم قانوني مكتوب بلا مصدر رسمي |
| A7-05 | «… "delete this project and all its copies" …» | **لم يُنفَّذ** | ADR-0009 §3 يعرّف **7 مواضع نسخ** ويشترط أمر حذف شامل + اختبار علامة. لا أمر ولا اختبار في الشجرة اليوم |
| A7-06 | «… and a data-protection compliance checklist for a qualified professional to review (not a compliance claim).» | **منفَّذ كقائمة أسئلة** | ADR-0009 §4: 8 أسئلة للمراجع، وكل سؤال بلا إجابة منّا، والبند بلا مصدر رسمي معلَّم «لم يُتحقق» |
| A7-07 | «Licenses: a license report for every component (PySide6 and its linking terms, Tesseract/PaddleOCR and models, Datashader, fonts) in docs/sources/ and shipped with the installer.» | **جزئي** | `docs/sources/licenses.md` مولَّد آليًا: **98 حزمة** بتعبير ترخيصها من `METADATA`. PySide6 وTesseract وPaddleOCR وDatashader **لم يُتحقق** (غير مثبّتة). **الشحن مع المثبّت لم يُنفَّذ**. قرار AGPL في ADR-0010 مسجّل **«بانتظار قرار المالك»** |
| A7-08 | «Optional local assistant (omni.assistant), opt-in, fully offline …» | **لم يُنفَّذ** | لا يوجد `src/omni/assistant/`. **وحاجز حقيقي:** `tests/test_architecture.py::test_every_package_is_assigned_to_a_layer` يفشل لأي حزمة بلا سطر في `LAYERS`، وهذا الملف **ممنوع عليّ** (ملك المنسّق) |
| A7-09 | «… turns an Arabic or English command into steps in the operation log, shown for my review.» | **لم يُنفَّذ** | نفس الحاجز |
| A7-10 | «It never executes without confirmation, makes no external calls …» | **لم يُنفَّذ** | نفس الحاجز |
| A7-11 | «… and is measured on a separate command test set.» | **لم يُنفَّذ** | نفس الحاجز؛ مجموعة أوامر منفصلة لم تُكتب |

## 2. ما أُنشئ في هذه النسخة

| الملف | الحجم | ماذا يقدّم |
| --- | --- | --- |
| `docs/adr/0008-rbac-local-app.md` | 4,806 بايت | ADR الـRBAC: من يفرضه، ما يحميه، ما لا يحميه، والبدائل المرفوضة |
| `docs/adr/0009-privacy-and-retention.md` | 6,766 بايت | ADR الخصوصية: PII، مدد الاحتفاظ، 7 مواضع «كل النسخ»، قائمة تحقق للمراجع |
| `docs/adr/0010-license-report.md` | 5,102 بايت | ADR تقرير التراخيص: التوليد من البيئة، الشحن، بوابة البناء، وقرار AGPL المفتوح |
| `docs/sources/licenses.md` | مولَّد | تقرير تراخيص لـ98 حزمة + جدول «ما ليس هنا ولماذا» + 3 مكوّنات تحتاج قرارًا |
| `docs/privacy.md` | 6,092 بايت | صفحة الخصوصية للمستخدم: ما يفعله البرنامج فعلاً، مدد الاحتفاظ، المواضع السبعة للحذف، قائمة المراجع، وجدول «حالة التنفيذ بصراحة» |
| `docs/sources/gen_licenses.py` | 5,105 بايت | مولّد التقرير نفسه، ليُعاد بنفس الناتج |

## 3. أهم ثلاث نتائج من القياس

1. **`pymupdf` 1.28.2**: بيانات الحزمة تقول `Dual Licensed - GNU AFFERO GPL 3.0 or
   Artifex Commercial License`. المشروع `Proprietary`، و`pymupdf` مثبّتة بدقة
   (`pymupdf==1.28.2` في `pyproject.toml`). هذا سؤال توزيع حقيقي قبل أي بيع، لا تفصيل.
   الخيارات الثلاثة مسجّلة في ADR-0010 والقرار لمحمد.
2. **`python-bidi` LGPL** و**`orjson` MPL-2.0**: التزامات قابلة للوفاء، لكنها تحتاج
   سطرًا في تقرير التراخيص المشحون، لا سكوتًا.
3. **`tests/test_architecture.py` يحكم على الحزم لا على الملفات**: أي حزمة جديدة
   (`omni.assistant`) تحتاج سطرًا في `LAYERS`، والملف ممنوع عليّ. بلا هذا السطر يفشل
   اختبار قائم — أي أن A7-08 لا يمكن تنفيذه بلا قرار من المنسّق.

## 4. القياسات (أوامر ونواتجها)

| # | الأمر | الناتج |
| --- | --- | --- |
| 1 | حلقة قراءة `METADATA` لكل `*.dist-info` في البيئة | **98 حزمة**، لكل واحدة تعبير ترخيصها ووجود ملف ترخيص |
| 2 | `.venv/bin/python docs/sources/gen_licenses.py` | `wrote docs/sources/licenses.md with 98 rows` |
| 3 | `pytest` على `test_security_pii.py` و`test_security_rbac.py` ضمن 10 ملفات | **159 passed in 1.37s** (مع اختبارات القواعد) |
| 4 | `pytest tests -q --collect-only` | **5017** اختبارًا، **24** خطأ تجميع (واجهة/PySide6) |
| 5 | `grep -rn reviewed_by src` | سطر واحد: `src/omni/rules/models.py:286` |

## 5. ما لم يُنفَّذ أو لم يُختبر (صريحًا)

| البند | الحالة | السبب | الأمر/البديل |
| --- | --- | --- | --- |
| `omni.assistant` (A7-08…11) | **لم يُنفَّذ** | (أ) بوابة القراءة غير مكتملة، (ب) يحتاج سطر `assistant` في `LAYERS` داخل `tests/test_architecture.py` وهو ممنوع عليّ | يحتاج قرار المنسّق: يضيف السطر بنفسه أو يأذن لي بتعديله |
| لفظ «تنظيم عمل» في الواجهة (A7-02) | **لم يُنفَّذ** | يحتاج كود واجهة + اختبار لفظ | بعد البوابة |
| أمر الحذف الشامل واختبار العلامة (A7-05) | **لم يُنفَّذ** | يحتاج كودًا | بعد البوابة؛ المواضع السبعة محددة في ADR-0009 |
| شحن تقرير التراخيص مع المثبّت (A7-07) | **لم يُنفَّذ** | يحتاج تعديل `packaging/**` وهو ممنوع عليّ | يحتاج من المنسّق/لين التغليف |
| PySide6/Tesseract/PaddleOCR/Datashader | **لم يُتحقق** | غير مثبّتة في بيئة الاختبار | الأوامر مكتوبة في `docs/sources/licenses.md` §«ما ليس في هذا الجدول» |
| `docs/assistant.md` | **لم يُكتب** | محتواه يعتمد على تنفيذ A7-08…11؛ كتابته الآن تعني وصف ما لم يُبنَ | يُكتب مع الكود |
| اختبارات `tests/test_rbac_*` و`test_privacy_*` الجديدة | **لم تُكتب** | لا كود جديد بلا بوابة | بعد البوابة |

## 6. خطة الإكمال

1. `A7-01/02`: تحويل ADR-0008 من «مقترح» إلى «مقبول» بعد موافقة المنسّق، ثم نص
   الواجهة «تنظيم عمل» + اختبار لفظ.
2. `A7-05`: `omni project delete --purge` + اختبار علامة على المواضع السبعة.
3. `A7-07`: بوابة في البناء تفشل عند مكوّن بلا ترخيص أو بترخيص محظور، وشحن
   `licenses.txt` مع المثبّت (يحتاج تنسيقًا مع مالك `packaging/**`).
4. `A7-08…11`: `omni.assistant` بعد قرار سطر `LAYERS`، بمجموعة أوامر اختبار منفصلة
   (عربي/إنجليزي) وبلا أي اتصال شبكي (اختبار يثبت غياب الشبكة).
