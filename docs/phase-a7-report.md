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
| A7-04 | «… retention periods …» | **منفَّذ** | `src/omni/security/retention.py`: `RetentionPolicy` بنافذة لكل صنف، `None` = بلا حذف تلقائي، رفض عدد سالب (`OMNI-SEC-021`) وتاريخ بلا منطقة زمنية (`OMNI-SEC-020`)، و`due()` بترتيب ثابت. `tests/test_privacy_retention.py` = 10 اختبارات |
| A7-05 | «… "delete this project and all its copies" …» | **منفَّذ** | `src/omni/security/purge.py`: يحذف المشروع والنسخ المسمّاة، يسجل ما لم يمسّه ولماذا (رابط رمزي)، يمسح مدخل «المشاريع الأخيرة»، ويرفض مجلد نظام/مستخدم/مجلدًا بلا `manifest.json` بلا `force` (`OMNI-SEC-030`). `tests/test_privacy_purge.py` = 9 اختبارات، منها **اختبار العلامة** على كل موضع. والربط بـ`omni project delete` في `src/omni/cli/main.py` اتنفّذ في `P21-51` (5 اختبارات في `tests/test_privacy_purge_cli.py`، §7) |
| A7-06 | «… and a data-protection compliance checklist for a qualified professional to review (not a compliance claim).» | **منفَّذ كقائمة أسئلة** | ADR-0009 §4: 8 أسئلة للمراجع، وكل سؤال بلا إجابة منّا، والبند بلا مصدر رسمي معلَّم «لم يُتحقق» |
| A7-07 | «Licenses: a license report for every component (PySide6 and its linking terms, Tesseract/PaddleOCR and models, Datashader, fonts) in docs/sources/ and shipped with the installer.» | **جزئي** | `docs/sources/licenses.md` مولَّد آليًا: **98 حزمة** بتعبير ترخيصها من `METADATA`. PySide6 وTesseract وPaddleOCR وDatashader **لم يُتحقق** (غير مثبّتة). **الشحن مع المثبّت لم يُنفَّذ**. قرار AGPL في ADR-0010 مسجّل **«بانتظار قرار المالك»** |
| A7-08 | «Optional local assistant (omni.assistant), opt-in, fully offline …» | **منفَّذ** | `src/omni/assistant/{__init__,settings,commands}.py`. متوقف افتراضيًا: `AssistantSettings(enabled=False)` و`plan()` بيرمي `AssistantDisabledError` (`OMNI-ASSIST-001`) لو مفيش تفعيل صريح. بلا شبكة: فحص AST لكل ملف + اختبار يخطط و`socket` بيرفض. LAYERS: `assistant: 11` في كوميت وكيل الريبو `859142e` |
| A7-09 | «… turns an Arabic or English command into steps in the operation log, shown for my review.» | **منفَّذ** | `plan()` يرجّع `CommandPlan`، و`to_operation_log()` بنفس شكل `omni.oplog.engine.Step`، و`render_ar()` نص مراجعة بيقول «لن تُنفَّذ قبل تأكيدك». 5 عمليات مدعومة: filter/select/head/sort_by/group_by، وكلها موجودة في `OPERATIONS` |
| A7-10 | «It never executes without confirmation, makes no external calls …» | **منفَّذ ومنفَّذ بالاختبار** | مفيش `execute/run/apply/commit/write` على `CommandPlan` ولا `PlannedStep` (اختبار parametrized)، والحزمة مش بتستورد ولا محرك خط الأنابيب ولا شبكة |
| A7-11 | «… and is measured on a separate command test set.» | **منفَّذ** | مجموعة أوامر منفصلة: `tests/test_assistant_commands_ar.py` (11) + `_en.py` (9) + `test_assistant_contract.py` (13) = **33 اختبارًا**، كلها في ملفات مستقلة عن بقية الشجرة. أحمر قبل: 3 أخطاء `ImportError`؛ أخضر بعد: `33 passed in 0.59s` |

## 2. ما أُنشئ في هذه النسخة

| الملف | الحجم | ماذا يقدّم |
| --- | --- | --- |
| `docs/adr/0008-rbac-local-app.md` | 4,806 بايت | ADR الـRBAC: من يفرضه، ما يحميه، ما لا يحميه، والبدائل المرفوضة |
| `docs/adr/0009-privacy-and-retention.md` | 6,766 بايت | ADR الخصوصية: PII، مدد الاحتفاظ، 7 مواضع «كل النسخ»، قائمة تحقق للمراجع |
| `docs/adr/0010-license-report.md` | 5,102 بايت | ADR تقرير التراخيص: التوليد من البيئة، الشحن، بوابة البناء، وقرار AGPL المفتوح |
| `docs/sources/licenses.md` | مولَّد | تقرير تراخيص لـ98 حزمة + جدول «ما ليس هنا ولماذا» + 3 مكوّنات تحتاج قرارًا |
| `docs/privacy.md` | 6,092 بايت | صفحة الخصوصية للمستخدم: ما يفعله البرنامج فعلاً، مدد الاحتفاظ، المواضع السبعة للحذف، قائمة المراجع، وجدول «حالة التنفيذ بصراحة» |
| `src/omni/assistant/{__init__,settings,commands}.py` | 19,182 بايت | المساعد المحلي: متوقف افتراضيًا، بلا شبكة، مخطِّط فقط (filter/select/head/sort_by/group_by)، ويرفض الجملة غير المعروفة |
| `tests/test_assistant_commands_ar.py` | 3,398 بايت | 11 اختبارًا على 8 جمل عربية |
| `tests/test_assistant_commands_en.py` | 2,618 بايت | 9 اختبارات على 8 جمل إنجليزية |
| `tests/test_assistant_contract.py` | 5,148 بايت | 13 اختبار عقد: الإيقاف الافتراضي، غياب الشبكة والتنفيذ، الحتمية، رفض المجهول |
| `docs/assistant.md` | 5,143 بايت | ما يفعله المساعد، الصيغ المدعومة، ما لا يفعله، وقياسه |
| `src/omni/security/retention.py` | 5,458 بايت | سياسة الاحتفاظ: نافذة لكل صنف، حدّ يوم الحدود، ورفض السالب والتاريخ بلا منطقة |
| `src/omni/security/purge.py` | 7,257 بايت | حذف المشروع ونسخه المسمّاة، مع حراسات (جذر، مجلد نظام، مجلد مستخدم، بلا manifest) وتقرير بما لم يُحذف |
| `tests/test_privacy_retention.py` | 4,594 بايت | 10 اختبارات احتفاظ |
| `tests/test_privacy_purge.py` | 5,708 بايت | 9 اختبارات حذف، منها اختبار العلامة |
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
| 6 | `pytest` على ملفات المساعد الثلاثة **قبل** وجود الحزمة (بعد `git stash push -u -- src/omni/assistant`) | **3 أخطاء تجميع**، `ImportError: cannot import name 'AssistantSettings'`، 0 نجاح |
| 7 | نفس الأمر بعد التنفيذ | **33 passed in 0.59s** |
| 8 | `pytest` على اختبارات القواعد والأمان والمساعد معًا (13 ملفًا) | **192 passed in 2.40s** (159 قبل هذه النسخة + 33 جديدة) |
| 9 | `ruff check` + `ruff format --check` + `mypy --strict` على `src/omni/assistant` والاختبارات الثلاثة | **كلها نضيفة** (`All checks passed!` · `6 files already formatted` · `Success: no issues found in 3 source files`) |
| 10 | `pytest tests/test_architecture.py` مع سطر `assistant: 11` مؤقتًا في `LAYERS` | **389 passed** — ثم أُزيل السطر ولم يُدرج في أي كوميت (الملف ملك وكيل الريبو) |
| 11 | نفس الأمر بدون السطر | **4 فشل، 385 نجاح**: `test_every_package_is_assigned_to_a_layer` + 3 حالات `test_imports_point_downwards_only[assistant/*.py]` — يعني الحزمة سليمة طبقيًا بمجرد وجود السطر |
| 12 | `pytest` على `tests/test_privacy_*.py` **قبل** وجود الوحدتين (بعد `git stash`) | **خطأا تجميع**: `ModuleNotFoundError: No module named 'omni.security.purge'`، 0 نجاح |
| 13 | نفس الأمر بعد التنفيذ | **19 passed in 0.59s** |
| 14 | `ruff check` + `ruff format --check` + `mypy --strict` على `src/omni/security` والاختبارين الجديدين | **نضيفة** (`All checks passed!` · `5 files already formatted` · `Success: no issues found in 2 source files`) |
| 15 | كل اختبارات اللين معًا (15 ملفًا: قواعد + أمان + خصوصية + مساعد) | **211 passed in 1.64s** |

## 5. ما لم يُنفَّذ أو لم يُختبر (صريحًا)

| البند | الحالة | السبب | الأمر/البديل |
| --- | --- | --- | --- |
| `omni.assistant` (A7-08…11) | **منفَّذ ومختبَر** | — | — |
| تكامل المساعد مع الواجهة | **لم يُنفَّذ** | `src/omni/ui/**` خارج نطاق اللين | يحتاج ربطًا من مالك الواجهة لعرض الخطة |
| أمر مركّب في المساعد («صفّي ثم رتّب») | **لم يُنفَّذ** | جملة واحدة = خطوة واحدة اليوم | مُعلَن في `docs/assistant.md` §5 |
| لفظ «تنظيم عمل» في الواجهة (A7-02) | **لم يُنفَّذ** | يحتاج كود واجهة + اختبار لفظ | بعد البوابة |
| أمر الحذف الشامل في الـCLI (A7-05) | **منفَّذ** | `P21-51` | `omni project delete` في `src/omni/cli/main.py`: يطبع الخطة أولًا، والحذف يحتاج `--purge` + `--confirm` باسم المشروع |
| شحن تقرير التراخيص مع المثبّت (A7-07) | **لم يُنفَّذ** | يحتاج تعديل `packaging/**` وهو ممنوع عليّ | يحتاج من المنسّق/لين التغليف |
| PySide6/Tesseract/PaddleOCR/Datashader | **لم يُتحقق** | غير مثبّتة في بيئة الاختبار | الأوامر مكتوبة في `docs/sources/licenses.md` §«ما ليس في هذا الجدول» |
| `docs/assistant.md` | **مكتوب** | يوثّق ما بُني فعلاً فقط | — |
| اختبارات `tests/test_rbac_*` و`test_privacy_*` الجديدة | **لم تُكتب** | لا كود جديد بلا بوابة | بعد البوابة |

## 6. خطة الإكمال

1. `A7-01/02`: تحويل ADR-0008 من «مقترح» إلى «مقبول» بعد موافقة المنسّق، ثم نص
   الواجهة «تنظيم عمل» + اختبار لفظ.
2. `A7-05`: **اكتمل** (`omni.security.purge` + 9 اختبارات، و`omni project delete` في الـCLI + 5 اختبارات، §7).
3. `A7-07`: بوابة في البناء تفشل عند مكوّن بلا ترخيص أو بترخيص محظور، وشحن
   `licenses.txt` مع المثبّت (يحتاج تنسيقًا مع مالك `packaging/**`).
4. `A7-08…11`: **اكتمل** (33 اختبارًا). المتبقي: ربط الخطة بالواجهة (خارج نطاقي) والأوامر المركّبة.

## 7. `P21-51` — ربط `omni project delete` في الـCLI (بند مستقل عن A7)

**البند:** `P21-51`.
**الاقتباس الحرفي (المصدر في المستودع):** `SPEC.md:72` —
«Privacy: PII handling, retention periods, "delete this project and all its copies",
and a data-protection compliance checklist for a qualified professional to review
(not a compliance claim).»
ونصّ الطلب من المنسّق: «اربط الأمر في الـCLI، بتأكيد صريح قبل الحذف (كتابة اسم المشروع
مثلًا، مش `-y` بس)، ويطبع اللي هيتحذف قبل ما يحذف.»

**الحالة قبل:** `grep -rn "project delete\|--purge" src/omni/cli` = صفر نتيجة؛ المكتبة
`omni.security.purge` موجودة ومختبَرة (9 اختبارات) لكن مفيش أمر بينادي عليها.

**ما اتعمل:**

| ملف | التغيير |
| --- | --- |
| `src/omni/cli/main.py` | أمر `project delete`: `--purge`، `--confirm <اسم>`، `--exports/--logs/--crashes/--cache` (متعدد)، `--recent-projects`، `--force` |
| `tests/test_privacy_purge_cli.py` | 5 اختبارات جديدة |
| `tests/test_privacy_purge.py` | إصلاح مقارنة العلامة: `MARKER.encode() in path.read_bytes()` (الملفات مكتوبة نصًّا) |

**السلوك، بالترتيب:** يطبع اسم المشروع (من `manifest.json`، ولو مفيش يرجع لاسم المجلد)
وكل مسار هيتحذف وملف «المشاريع الأخيرة»، **وبعدها** يقف. الحذف يحتاج `--purge` **و**
`--confirm` مساوي لاسم المشروع بالحرف. `--purge` لوحده أو اسم غلط = خروج بكود `2` ورسالة
فيها الاسم المتوقّع. رفض `omni.security.purge` (`PurgeRefusedError`) بيطبع رسالته ويخرج
بكود `2`. بعد الحذف بيطبع `PurgeReport` كـJSON فيه `complete`.

**الأحمر قبل / الأخضر بعد** (نفس الملف، على نسخة `5e92912b` بدون الأمر):

| القياس | النتيجة |
| --- | --- |
| قبل | `pytest tests/test_privacy_purge_cli.py` = **5 failed** (`No such command 'delete'` / خروج بكود مختلف) |
| بعد | `pytest tests/test_privacy_purge_cli.py` = **5 passed** |
| مع المكتبة والـCLI والعمارة | `pytest tests/test_privacy_purge.py tests/test_privacy_retention.py tests/test_privacy_purge_cli.py tests/test_cli_commands.py tests/test_cli_demo.py tests/test_architecture.py` = **429 passed** |

**الجودة:** `ruff check` و`ruff format --check` و`mypy --strict` على
`src/omni/cli/main.py` + الملفين = نضيف (`PLR0917` على الأمر مكتوم بـ`noqa` مع سبب، زي
باقي أوامر الـCLI في نفس الملف).

**لم يُختبر:** تشغيل الأمر على مشروع حقيقي فيه بيانات مستخدم (كل الاختبارات على مشاريع
مؤقتة في `tmp_path`). الأمر: `omni project delete <مجلد> --purge --confirm "<الاسم>"`.
