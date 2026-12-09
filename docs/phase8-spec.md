# مواصفة المرحلة 8: حزمة التدقيق

## 1. نص المواصفة كما وصلت

PHASE 8 - AUDIT PACK

Deliver: Benford suite, sequence gap/duplicate tests, round-number and threshold analysis, journal-entry testing library, sampling engine (MUS, attribute, stratified, random with documented seed/method and evaluation of results), three-way match, aging, duplicate vendor/related-party detection, SoD checks, working-paper generator with tick marks and cross-references.

Tests: seeded-fraud datasets with measured detection rates, sampling statistical validity tests, reproducibility tests.

## 2. ملاحظات وصلت مع المواصفة

1. المصطلحات المصرية في التدقيق: عينة إحصائية، MUS/PPS، أوراق عمل، tick marks، cross-references، والواجهة والتقرير بالعربية.
2. Benford على بيانات بشكل واقعي أو مولّدة معلنة، لا على أرقام عشوائية موزّعة بالتساوي.
3. MUS يقارن بمرجع منشور، لا بحسابي أنا.
4. مجموعة الغش المزروعة تُعلن مولّدة، وبرقم لكل نوع.
5. إثبات قابلية الإعادة بتشغيلين وهاش.
6. كل بند برقم أو «لم يُختبر» بسببه وبديله.

## 3. خطة الوحدات

| # | الوحدة | الملف | ما تنتجه |
| --- | --- | --- | --- |
| 1 | حزمة Benford | `src/omni/assurance/benford.py` | توزيع متوقع، اختبار كاي مربع، MAD مع نطاقات Nigrini، وشرط انطباق بالمدى |
| 2 | فحوص التسلسل | `src/omni/assurance/sequence.py` | ناقص، مكرر، خارج الترتيب، ونطاقات النقص |
| 3 | الأرقام المستديرة والعتبات | `src/omni/assurance/roundness.py` | نسبة المضاعفات، الذيول المتكررة، وتكتل ما تحت الحد |
| 4 | مكتبة فحص القيود | `src/omni/assurance/journal.py` | قيد غير متوازن، مبلغ مستدير، تاريخ عطلة، ترحيل بأثر رجعي، خارج ساعات العمل، حساب نادر، قيد بطرف واحد |
| 5 | محرك العينات | `src/omni/assurance/sampling.py` | MUS/PPS، عينة صفات، طبقية، عشوائية ببذرة معلنة، وتقييم النتائج |
| 6 | المطابقة الثلاثية | `src/omni/assurance/threeway.py` | أمر شراء × إذن استلام × فاتورة، بسماحية وسبب لكل استثناء |
| 7 | الأعمار | `src/omni/assurance/aging.py` | خانات 0/30/60/90/أكثر بتاريخ قياس |
| 8 | الموردون والأطراف ذات العلاقة | `src/omni/assurance/vendors.py` | مورد مكرر بالاسم والعنوان والـIBAN، وطرف ذو علاقة بمؤشرات مشتركة |
| 9 | فصل المهام | `src/omni/assurance/sod.py` | مصفوفة أدوار وقواعد تعارض |
| 10 | مولّد أوراق العمل | `src/omni/assurance/workingpaper.py` | ترقيم مرجعي، علامات تدقيق (tick marks)، وإحالات متقاطعة |
| 11 | مجموعة الغش المزروعة | `tests/corpus_audit.py` | بيانات مولّدة معلنة بحقيقة مزروعة ورقم لكل نوع |
| 12 | قابلية الإعادة | `src/omni/assurance/reproduce.py` | JSON قانوني وهاش لنتيجتين |

## 4. قرارات تحتاج كلمة محمد قبل ما الأرقام تبقى نهائية

1. **جدول معامل الموثوقية في MUS.** الطريقة المنشورة تعتمد على معاملات من جدول AICPA. لا يوجد الكتاب على الجهاز. الخطة: حساب الحد الأعلى للخطأ بصيغة بواسون المنشورة، ومقارنتها بجدول منشور على الشبكة إن وُجد، وإن لم يوجد يُكتب «لم يُختبر مقابل الجدول المطبوع» مع السبب والبديل.
2. **طريقة تقييم عينة الصفات:** الحد الأعلى بطريقة Clopper-Pearson أم Poisson. الاقتراح: Clopper-Pearson لأنه محافظ ومحسوب بدقة، مع ذكر الفرق.
3. **مصفوفة فصل المهام:** الأدوار المفترضة (إعداد، اعتماد، ترحيل، دفع، تسوية بنكية). هل نأخذها من وصف محمد لوظائف عميل ما، أم مصفوفة عامة معلنة؟
4. **معدلات الغش المزروعة:** لكل نوع رقم مستهدف (مثلًا 3% قيود غير متوازنة، 5% أرقام مستديرة). تُعلن مولّدة، وتُقاس نسبة الكشف لكل نوع.
