# ما اختفى من الشجرة منذ `72666eb5`

`72666eb5` هي آخر شجرة بُنيت على ويندوز واشتغلت فعلًا. القايمة دي مقارنة
اسمية بينها وبين هذه الشجرة (مخرَج `diff -rq`)، وكل سطر له حكم:

- **restored**: كان في `72666eb5` و**لازم** يكون موجود هنا.
- **intentional**: مش موجود بقرار، والسبب مكتوب.
- **lost-original**: لازم يرجع، بس **الأصل مش موجود في الأرشيف**. مسموح بشرط وجود
  `covered-by`: ملف اختبار جديد بيغطي نفس العقد اللي الملف الضايع كان بيحميه.
- **pending-restore**: لسه مستني الأصل. **وجود أي سطر بالحالة دي = الاختبار بيفشل.**

أي ملف في `72666eb5` ومش في القايمة دي = الاختبار بيفشل. وأي سطر هنا حالته
`restored` والملف مش موجود = الاختبار بيفشل. ده الحارس اللي بيمنع الدمج الجاي
إنه يشيل كود أو اختبار في صمت.

| الملف | الحكم | السبب | covered-by |
| --- | --- | --- | --- |
| `packaging/ocr_bundle.py` | restored | الـspec بيستورد منه `VENDOR_FOLDER` و`problems`؛ من غيره البناء مش بيعدّي | — |
| `packaging/BUNDLED-OCR.md` | restored | التعليمات اللي الـspec بيشاور عليها | — |
| `packaging/FROZEN-WORKER.md` | lost-original | تعليمات العامل في المبنية؛ الأصل مش في الأرشيف | `tests/test_worker_dispatch_guard.py` |
| `tests/test_parser_worker_dispatch.py` | lost-original | **الاختبار اللي كان هيمسك عيب الـP0**؛ الأصل مش في الأرشيف | `tests/test_worker_dispatch_guard.py` |
| `tests/test_plugin_worker_dispatch.py` | lost-original | نفس السبب للإضافات؛ الأصل مش في الأرشيف | `tests/test_worker_dispatch_guard.py` |
| `tests/test_worker_stdio_contract.py` | lost-original | عقد stdin/stdout بين الأب والطفل؛ الأصل مش في الأرشيف | `tests/test_worker_dispatch_guard.py` |
| `tests/test_bundled_ocr.py` | lost-original | المحرك المتضمّن؛ الأصل مش في الأرشيف، ومخرج `--ocr-check` الحقيقي بيغطيه | `tests/test_worker_dispatch_guard.py` |
| `tests/test_ocr_bundle.py` | lost-original | فحص `ocr_bundle` اللي بيوقف البناء؛ الأصل مش في الأرشيف | `tests/test_nothing_removed_since_72666eb5.py` |
| `tests/test_ocr_check.py` | lost-original | `--ocr-check`؛ الأصل مش في الأرشيف | `tests/test_worker_dispatch_guard.py` |
| `src/omni/ui/views/connections.py` | intentional | اتنقل لـ`design/reference/views/` بقرار: الشاشة مش موصولة، ونقلها بره الحزمة أصدق من شاشة ميتة | — |
| `src/omni/ui/views/license.py` | intentional | نفس قرار `connections.py`: اتنقلت لـ`design/reference/views/` | — |
| `src/omni/ui/widgets/connections.py` | intentional | الويدجت اللي الشاشة المنقولة بتستعمله، اتنقل معاها | — |
| `src/omni/ui/widgets/license.py` | intentional | الويدجت اللي شاشة الترخيص المنقولة بتستعمله، اتنقل معاها | — |
| `tests/test_ui_connections.py` | intentional | بيختبر الشاشة اللي اتنقلت؛ نسخته في `design/reference/views/tests/` | — |
| `tests/test_ui_license.py` | intentional | بيختبر شاشة الترخيص اللي اتنقلت؛ نسخته في `design/reference/views/tests/` | — |
| `.coverage` | intentional | مخرَج أداة، مش كود | — |
| `rust/omni_dedup/target` | intentional | مخرَج بناء، مش كود | — |
