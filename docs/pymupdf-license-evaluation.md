# PyMuPDF والترخيص: تقييم مكتوب قبل البيع

> **الخلاصة في سطر:** PyMuPDF بيتشحن جوّه المثبّت، ورخصته **AGPL-3.0 أو ترخيص Artifex تجاري مدفوع**. مع نسخة مدفوعة مغلقة المصدر ومفيش ترخيص مدفوع، الاستمرار عليه معناه إن كل كود التطبيق يبقى مطلوب نشره تحت AGPL لكل من يستلم نسخة. فالاختيار الواقعي: **استبداله بمكوّنات مرخصة ترخيصًا سماحيًا**، والتكلفة محسوبة تحت.

المرجع الحرفي: بند A7 في ADDENDUM A — «Licenses: a license report for every component (PySide6 and its linking terms, Tesseract/PaddleOCR and models, Datasher, fonts) in docs/sources/ and shipped with the installer».

## 1. هل PyMuPDF بيتشحن فعلًا في المثبّت؟ نعم — والدليل من الشجرة

| الدليل | الموضع |
| --- | --- |
| اعتمادية وقت تشغيل مثبّتة على إصدار واحد | `pyproject.toml:50` → `"pymupdf==1.28.2"` |
| نفس التثبيت في بناء ويندوز | `packaging/requirements-win-build.txt:37` → `pymupdf==1.28.2` |
| مفيش استثناء ليه من الحزمة | `packaging/omnianalyzer.spec:149-155` قائمة `excludes` فيها paddleocr وpaddlepaddle وmatplotlib.tests وpandas.tests وPySide6.QtWebEngineCore — **ومفيش pymupdf** |
| كود بيشحن بيستورده | `src/omni/extract/pdf.py`, `tables.py`, `forms.py`, `ocr.py`, `engine.py`, `src/omni/reporting/pdf.py` |
| المكتبة الأصلية نفسها موجودة في الحزمة المثبتة | `pymupdf-1.28.2` فيه `libmupdf.so.28.2` و`_mupdf.so` |

PyInstaller بيجمع أي حزمة مستوردة من كود بيشحن، فالمكتبة الأصلية (C) بتبقى جوّه الـexe. اللي **لم يُختبر** بالنص: إننا نفتح الـinstaller المبني ونشوف الـDLLs جوّه. الأوامر للتأكيد (على جهاز ويندوز أو على مخرجات رن ويندوز):
```
7z l OmniAnalyzer-Setup.exe | findstr /i "mupdf fitz pymupdf"
```
أو من مخرجات الرن `omnianalyzer-windows-evidence` بعد فك الـ7z.

## 2. الترخيص: النص من المصدر

**بيانات الحزمة على PyPI** (`https://pypi.org/pypi/PyMuPDF/json`، الحقل `info.license`):
> Dual Licensed - GNU AFFERO GPL 3.0 or Artifex Commercial License

**Artifex نفسه** (`https://artifex.com/licensing/`، سطر 8 و38 و46 و50):
> Most of our products are dual-licensed under open source with the GNU AGPLv3 license … or with commercial license agreements.
> Any modifications to our open-source must be disclosed under the AGPL, including sharing the modified code with any users interacting with it.
> You cannot deploy our open-source as part of a server-based application or service, without disclosing your own application's full source code under AGPL to any users interacting with it.
> If you can't meet the requirements of the GNU AGPLv3 above, a commercial license is required.

**نص AGPL-3.0** (`https://www.gnu.org/licenses/agpl-3.0.txt`):
- تعريف «convey» (سطر 87–89): «any kind of propagation that enables other parties to make or receive copies». بيع نسخة من المثبّت = convey.
- البند 6 «Conveying Non-Source Forms» (سطر 233–237): «You may convey a covered work in object code form under the terms of sections 4 and 5, provided that you also convey the machine-readable Corresponding Source under the terms of this License».
- تعريف «Corresponding Source» (سطر 122): كل ما يلزم لبناء العمل وتشغيله.

**معنى ده عمليًا للمنتج:** `import pymupdf` بيحمّل `libmupdf` في نفس العملية، فالتطبيق والمكتبة عمل واحد من ناحية الترخيص (combined work) في القراءة الآمنة. لو استلم عميل نسخة مدفوعة، AGPL بتطلب منه مصدر «العمل المغطى» كامل. يعني إما ننشر كود المنتج كله تحت AGPL — وده يقتل فكرة البيع — أو ترخيص Artifex تجاري، وهو مستبعد لأن محمد على الخدمات المجانية.

**نقطتان إضافيتان لسه محتاجين قرار (مش من شغلي):**
- مفيش ملف `LICENSE` في جذر المستودع أصلًا، و`docs/dependencies.md` ملهاش عمود ترخيص. الاتنين مطلوبين قبل البيع، ومكانهم في تقرير تراخيص A7 عند لين C.
- المستودع **عام** حاليًا. AGPL مع مستودع عام معناها إن المصدر متاح للجميع — وده بيكسر شرط البيع المغلق أكثر.

## 3. اللي بيتأثر فعليًا بالأرقام

**كود المصدر — 6 ملفات + سكربت، 1,903 سطر:**

| الملف | السطور | اللي بيستخدمه من PyMuPDF |
| --- | --- | --- |
| `src/omni/extract/tables.py` | 562 | `page.find_tables()` (مرتين، واحدة بـ`strategy="text"`)، `page.get_drawings()` (مرتين)، `page.get_text("words")` (مرتين) |
| `src/omni/extract/ocr.py` | 563 | `page.get_pixmap(dpi, colorspace=csGRAY)`، `pixmap.tobytes("png")`، `pymupdf.open()` |
| `src/omni/extract/engine.py` | 379 | `page.get_images(full=True)` |
| `src/omni/extract/pdf.py` | 181 | `pymupdf.open`، `get_text("words")`، `get_text("dict")`، `get_images`، `get_pixmap`، `tobytes("png")`، `is_form_pdf` |
| `src/omni/reporting/pdf.py` | 165 | `pymupdf.open`، `page_count`، `page.get_text()` (مرتين) |
| `src/omni/extract/forms.py` | 53 | `document.is_form_pdf`، `page.widgets()`، `field_name`، `field_type_string`، `field_value`، `choice_values`، `rect` |
| `scripts/make_sample_report.py` | 104 | `get_pixmap`، `save` |

**الاختبارات — 35 ملف، 6,996 سطر، 249 اختبار** (من إجمالي 313 ملف اختبار في السويت). منها 15 ملف بيستورد PyMuPDF مباشرة (143 اختبار)، والباقي بيمتحن نفس السلوك من فوق (`test_extract_table_strategy.py`, `test_extract_units.py`, `test_imports_extra.py`, `tests/corpus_pdf.py`, `tests/fuzz/*`).

**حرّاس الـCI:** `ci.yml:41-45` و`windows.yml:85-89` بيقارنوا رقم PyMuPDF في `pyproject.toml` و`requirements-win-build.txt` ويفشلوا لو اختلفوا. بيتشالوا مع الاستبدال.

**إعداد mypy:** `pyproject.toml:327` فيه override لـ`omni.extract.*` عشان PyMuPDF مش بيشحن stubs. بعد الاستبدال ممكن يتشال أو يتضيّق.

## 4. البدائل المرخصة — والاستخدام مقابلها

| الحاجة | PyMuPDF الحالي | البديل | الترخيص | الفرق |
| --- | --- | --- | --- | --- |
| فتح مستند وعدّ الصفحات | `pymupdf.open`, `page_count` | `pypdfium2.PdfDocument` | Apache-2.0 / BSD-3-Clause (وPDFium نفسه BSD-3) | مباشر |
| رندر صفحة PNG | `get_pixmap(dpi).tobytes("png")` | `page.render(scale=dpi/72).to_pil()` | نفسه | مباشر، والسرعة مقاربة |
| كلمات بإحداثيات | `get_text("words")` | `pdfplumber` `page.extract_words()` (x0/x1/top/bottom) | MIT | مباشر تقريبًا |
| بلوكات بخط وحجم | `get_text("dict")` | `pdfplumber` `page.chars` (fontname, size) + تجميع بنفسنا | MIT | **بيحتاج كتابة تجميع** (≈120 سطر) |
| خطوط ورسم (قواعد الجداول) | `get_drawings()` | `pdfplumber` `page.lines`, `.rects`, `.curves` | MIT | مباشر: نفس الحقول |
| كشف الجداول | `find_tables()` | `pdfplumber` `page.find_tables()` أو منطقنا الحالي | MIT | **مفيش مقابل واحد لواحد** — أكبر خطر |
| حقول النماذج | `page.widgets()` | `pypdf` `get_fields()` | BSD-3-Clause | مباشر للقراءة؛ أنواع الحقول وقوائم الاختيار مختلفة |
| عدّ الصور | `get_images(full=True)` | `pypdfium2` `page.get_objects(filter=IMAGE)` | Apache-2.0 / BSD-3 | مباشر |
| نص للتحقق من تقرير | `get_text()` | `pypdfium2` `textpage` | Apache-2.0 / BSD-3 | مباشر |

مصادر التراخيص (مقروءة من بيانات الحزم على PyPI في 10 ديسمبر 2026):
- `https://pypi.org/pypi/pypdfium2/json` → `license: BSD-3-Clause, Apache-2.0, dependency licenses` (الإصدار 5.15.2)
- `https://pypi.org/pypi/pdfplumber/json` → `License :: OSI Approved :: MIT License` (0.11.11)
- `https://pypi.org/pypi/pdfminer.six/json` → `license_expression: MIT` (20260107)
- `https://pypi.org/pypi/pypdf/json` → `license_expression: BSD-3-Clause` (7.3.1)

ملاحظة: pdfplumber مبني على pdfminer.six، والاتنين MIT، فمفيش سلسلة ترخيص مفاجئة. pypdfium2 غلاف حول PDFium اللي جاي من Chromium بترخيص BSD-3-Clause.

## 5. خطة الاستبدال على مراحل (كل مرحلة كوميت واختباراتها)

| المرحلة | الملفات | الحجم | الخطر |
| --- | --- | --- | --- |
| 1. فتح ورندر وصور | `extract/pdf.py` (جزء)، `extract/ocr.py` (3 مواضع)، `extract/engine.py` (موضع)، `reporting/pdf.py`، `scripts/make_sample_report.py` | ~450 سطر متأثر | منخفض |
| 2. كلمات وبلوكات | `extract/pdf.py` (باقي)، تجميع البلوكات الجديد | ~250 سطر، منها ~120 جديد | متوسط |
| 3. الجداول | `extract/tables.py` بالكامل | 562 سطر | **الأعلى** — `find_tables` مفيش له مقابل، ومنطق القواعد والدمج هيتكتب على `lines`/`rects` |
| 4. النماذج | `extract/forms.py` على pypdf | 53 سطر | متوسط (أنواع الحقول) |
| 5. التنظيف | `pyproject.toml`، `requirements-win-build.txt`، حرّاس `ci.yml`/`windows.yml`، override الـmypy، `docs/dependencies.md` | صغير | منخفض |

**تقدير الوقت (تقدير مش قياس):** 6 إلى 10 أيام عمل لشخص واحد. الأساس: ~35 موضع نداء API في 7 ملفات، و249 اختبار متأثر، وأغلب الوقت في إعادة معايرة الاستخراج (المرحلة 3) مش في النداءات نفسها.

**مخاطر لازم تتقال قبل البدء:**
1. **النتائج هتتغير.** PyMuPDF وpdfminer مش بيطلّعوا نفس تقسيم الكلمات/البلوكات ولا نفس حدود الجداول. أي اختبار بيقارن إحداثيات أو ناتج استخراج حرفي لازم يتعاير من جديد، وده **بيقلل** قيمة الاختبارات كدليل مؤقتًا (اختبار معايَر على نفسه). لازم نثبت إن التغيير مقصود ومفهوم، مش نعدّل التوقّع لحد ما يبقى أخضر.
2. **السرعة.** pdfminer/pdfplumber أبطأ من MuPDF في استخراج النص (فرق بيتراوح بين 5 و30 ضعف حسب المستند في تجارب عامة — **لم يُقس عندنا**). لازم نقيسه على الجهاز المرجعي بأداة `benchmarks/` (A3) قبل ما نقرر النهائي.
3. **الجداول.** `find_tables` بتاعة PyMuPDF فيها كشف مبني على الرسم والنص؛ pdfplumber عنده `find_tables` مختلفة. احتمال حقيقي إن دقة الجداول تقل في ملفات معينة، ولازم مجموعة اختبار حقيقية (corpus A4) تحكم.
4. **الحجم.** الحزمة المثبتة عندنا على لينكس 63 ميجا، منها `libmupdf.so.28.2` 36.2 ميجا و`_mupdf.so` 15.5 ميجا. استبدالها بـpdfium + pdfminer + pypdf ممكن يكبّر المثبّت أو يصغّره — **لم يُقس على ويندوز ولا على المثبّت**.

## 6. اللي لم يُتحقق

- إن الـDLLs موجودة فعليًا جوّه الـinstaller المبني (الأمر فوق).
- أرقام أداء المقارنة بين MuPDF والبدائل على ملفاتنا (محتاجة تشغيل على الجهاز المرجعي).
- إن كان أي جزء من كودنا الحالي انكتب بنسخ من كود MuPDF (لو حصل، ده بيسري عليه الترخيص حتى بعد الاستبدال) — محتاج مراجعة قراءة للـ`extract/` كلها، مش تقدير.
- هل PySide6 (LGPL) وTesseract/PaddleOCR وDatashader وخطوط التقارير عندها نفس المشكلة — ده نطاق تقرير A7 الكامل عند لين C، مش هنا.

## 7. التوصية

1. **نستبدل PyMuPDF** قبل أي بيع. مفيش طريق تاني بلا فلوس: AGPL أو ترخيص مدفوع، والاتنين مش متاحين.
2. الترتيب: المرحلة 1 و2 الأول (منخفض/متوسط الخطر وبيرفعوا معظم الاعتماد)، ثم 3 (الجداول) على corpus حقيقي، ثم 4، ثم 5.
3. مفيش دمج لـ`main` قبل ما 249 اختبار يبقوا أخضر على الفرع المدمج، وكل تغيير في توقّع مكتوب سببه في الـcommit.
4. لحد ما الاستبدال يخلص، أي نسخة بتتوزّع بتحمل AGPL. لو فيه نسخة هتطلع لمحمد أو لحد تاني قبل كده، لازم يعرف الحكاية بالنص.
