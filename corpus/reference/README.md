# corpus/reference/ — مخرجات مرجعية، ومعاها طريقة توليدها وإصدارات الأدوات

الملف `clean.expected.json` بيحمل القيم المتوقعة لـ`corpus/files/clean.xlsx`، ومعاها:
- **بصمة الملف اللي بيوصفه** (`source_sha256`) — لو الـworkbook اتغيّر، المرجع ما يبقاش
  بيوصفه ولازم يتولّد من جديد.
- **طريقة التوليد** (`method`): حسبة `Decimal` من خلايا الـworkbook مباشرة.
- **إصدارات الأدوات** (`tool_versions`): بايثون، `openpyxl`، ونظام التشغيل.
- **الصيغة الأصلية** لكل صف (`formula_in_source`) مقروءة من الخلية نفسها (`=B2*C2`)،
  مش معاد بناؤها.

## الحد الصريح

المرجع ده **تنفيذ تاني** للحسبة (بايثون `decimal`)، مش أداة خارجية. الأداة الخارجية
اللي الـaddendum بيسميها هي إعادة حساب Excel/LibreOffice، و**LibreOffice مش مثبّت على
الجهاز اللي اتبنى فيه الملف**، فالسطر مسجّل `لم يُختبر` مع الأمر اللي بيطلّعه:

```bash
soffice --headless --convert-to xlsx --outdir corpus/reference corpus/files/clean.xlsx
```

يعني: القيم المخزّنة **متحقَّقة بحسبة مستقلة**، و**غير متحقَّقة بأداة خارجية**. الاتنين
مكتوبين في الملف نفسه، مش في تقرير منفصل.

## إعادة التوليد والفحص

```bash
python corpus/reference/build_reference.py          # يكتب الملف من جديد
python corpus/reference/build_reference.py --check  # يقارن المخزَّن بالحسبة الحالية
```
