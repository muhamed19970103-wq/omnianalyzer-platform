# ما اختفى من الشجرة منذ `72666eb5`

`72666eb5` هي آخر شجرة بُنيت على ويندوز واشتغلت فعلًا. القايمة دي مقارنة
اسمية بينها وبين هذه الشجرة (مخرَج `diff -rq`)، وكل سطر له حكم:

- **restored**: كان في `72666eb5` و**لازم** يكون موجود هنا.
- **intentional**: مش موجود بقرار، والسبب مكتوب.
- **pending-restore**: لازم يرجع، والنسخة الأصلية مطلوبة من الشجرة القديمة.

أي ملف في `72666eb5` ومش في القايمة دي = الاختبار بيفشل. وأي سطر هنا حالته
`restored` والملف مش موجود = الاختبار بيفشل. ده الحارس اللي بيمنع الدمج الجاي
إنه يشيل كود أو اختبار في صمت.

| الملف | الحكم | السبب |
| --- | --- | --- |
| `packaging/ocr_bundle.py` | restored | الـspec بيستورد منه `VENDOR_FOLDER` و`problems`؛ من غيره البناء مش بيعدّي |
| `packaging/BUNDLED-OCR.md` | restored | التعليمات اللي الـspec بيشاور عليها |
| `packaging/FROZEN-WORKER.md` | pending-restore | تعليمات العامل في المبنية؛ النسخة الأصلية مطلوبة من `72666eb5` |
| `tests/test_parser_worker_dispatch.py` | pending-restore | **الاختبار اللي كان هيمسك عيب الـP0**؛ النسخة الأصلية مطلوبة |
| `tests/test_plugin_worker_dispatch.py` | pending-restore | نفس سبب اختبار القارئ، للإضافات: العلم و`-m` بيوصلوا لعامل الإضافة |
| `tests/test_worker_stdio_contract.py` | pending-restore | عقد stdin/stdout بين الأب والطفل |
| `tests/test_bundled_ocr.py` | pending-restore | المحرك المتضمّن: إن البناء بيلاقي tesseract جواه ويوجّه القارئ ليه |
| `tests/test_ocr_bundle.py` | pending-restore | بيختبر `ocr_bundle` نفسه: مجلد المحرك والفحص اللي بيوقف البناء |
| `tests/test_ocr_check.py` | pending-restore | `--ocr-check`: المخرج اللي بيقول المحرك واللغات ووجود العربية |
| `src/omni/ui/views/connections.py` | intentional | اتنقل لـ`design/reference/views/` بقرار: الشاشة مش موصولة، ونقلها بره الحزمة أصدق من شاشة ميتة |
| `src/omni/ui/views/license.py` | intentional | نفس قرار `connections.py`: اتنقلت لـ`design/reference/views/` |
| `src/omni/ui/widgets/connections.py` | intentional | الويدجت اللي الشاشة المنقولة بتستعمله، اتنقل معاها |
| `src/omni/ui/widgets/license.py` | intentional | الويدجت اللي شاشة الترخيص المنقولة بتستعمله، اتنقل معاها |
| `tests/test_ui_connections.py` | intentional | بيختبر الشاشة اللي اتنقلت؛ نسخته في `design/reference/views/tests/` |
| `tests/test_ui_license.py` | intentional | بيختبر شاشة الترخيص اللي اتنقلت؛ نسخته في `design/reference/views/tests/` |
| `.coverage` | intentional | مخرَج أداة، مش كود |
| `rust/omni_dedup/target` | intentional | مخرَج بناء، مش كود |
