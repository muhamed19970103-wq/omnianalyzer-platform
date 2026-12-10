# مواصفة الرسوم — Chart Specification

## 1. لماذا مواصفة وليست استدعاءات رسم

الرسم في هذه المنصة **دليل**، لا زينة. لذلك كل رسم يُوصف ببيانات (JSON) تحمل: البيانات
المصدرية بهاشها، التحويلات المطبّقة، وما فعلناه بالبيانات (تجميع، اختزال)، والاتجاه والخط.

النتيجة: رسم قابل لإعادة الإنتاج، قابل للمقارنة (diff)، قابل للتصدير، وقابل للمراجعة.

## 2. البنية

```mermaid
classDiagram
  class ChartSpec {
    +str chart_id
    +MarkType mark
    +DataRef data
    +map~Channel,FieldRef~ encoding
    +Transform[] transforms
    +Scale[] scales
    +Axis[] axes
    +bool show_values "الشاشة: مقفول، التقرير: مفتوح"
    +Legend legend
    +Integrity integrity
    +Theme theme
    +str content_hash()
  }
  class DataRef {
    +str dataset_id
    +str dataset_hash
    +str query_id
    +int row_count
    +str[] columns
  }
  class Integrity {
    +bool aggregated
    +str[] aggregation_labels
    +Downsampling downsampling
    +int plotted_row_count
    +int source_row_count
  }
  class Theme {
    +str palette_id
    +str direction "rtl|ltr"
    +str font_arabic
  }
  ChartSpec --> DataRef
  ChartSpec --> Integrity
  ChartSpec --> Theme
```

## 3. قواعد النزاهة (Integrity rules) — كلها مفروضة بالكود

| # | القاعدة | لماذا | الاختبار |
|---|---|---|---|
| C1 | نوع الرسم يحدد القنوات الإلزامية | لا رسم أعمدة بلا مقياس | `test_missing_required_channel_is_rejected` |
| C2 | كل قناة تشير إلى عمود موجود فعلًا | لا رسم على عمود وهمي | `test_unknown_column_is_rejected` |
| C3 | أي تجميع يجب أن يكون معلنًا في `integrity` ومُسمّى | التجميع الخفي يخفي الحقيقة | `test_aggregation_must_be_declared` |
| C4 | أي اختزال (LTTB) يجب أن يعلن عدد النقاط قبل وبعد | «10M نقطة» لا تُرسم كلها، ويجب أن يُقال | `test_downsampling_must_be_declared` |
| C5 | المحور اللوغاريتمي لا يقبل نطاقًا ≤ 0 | خطأ رياضي صامت | `test_log_scale_rejects_non_positive_domain` |
| C6 | المحور المكسور يجب أن يحمل سببًا وأن يُعلَن في التسمية | كسر المحور بلا تسمية = تلاعب | `test_broken_axis_must_be_labelled` |
| C7 | عدد النقاط المرسومة لا يتجاوز المصدرية | رقم مستحيل = خطأ | `test_plotted_cannot_exceed_source` |
| C8 | الخط والألوان والاتجاه جزء من المواصفة | رسم عربي RTL يجب أن يُعاد بنفس الشكل | `test_valid_spec_hashes_stably` |

## 4. لوحات الألوان

- الافتراضي `okabe_ito` (8 ألوان آمنة لعمى الألوان)، وبديل `viridis` للتدرجات المتصلة.
- ممنوع استخدام اللون وحده للدلالة؛ كل لون مصحوب بشكل أو نمط أو تسمية.
- الرسم يحمل دائمًا: العنوان، مصدر البيانات (dataset hash)، ونص التحويل إن وُجد.

## 5. العربية و RTL

| العنصر | القرار |
|---|---|
| اتجاه المستند | `direction: rtl` افتراضيًا |
| الخطوط | `Noto Naskh Arabic` للنص العربي، `Inter` للاتيني |
| الأرقام | تُعرض حسب إعداد المستخدم (عربية-هندية ٠١٢ أو لاتينية 012) بلا تغيير للقيمة المخزّنة |
| التسميات | عنوان عربي + إنجليزي إلزامي في كل محور |
| المحاذاة | النص العربي يُشكَّل (shaping) في طبقة العرض، لا في البيانات |

## 6. الأرقام على الأعمدة: `show_values`

| السياق | القيمة | لماذا |
|---|---|---|
| الشاشة (رسم تفاعلي) | `false` | فيه hover، ورقم على كل عمود بيزحم الرسم |
| التقرير المطبوع (PDF/Word/HTML) | `true` | محدش بيعمل hover على ورقة، والرقم على العمود هو اللي بيخلي القارئ يتحقق من الصورة |

- الافتراضي في المواصفة `false`، والجسر بين التقارير والراسم (`figure_for`) بيفتحه،
  والسبيك اللي بيتحفظ جنب الصورة بيسجّل القيمة اللي اترسمت بيها.
- الرقم بيتكتب عند نهاية عموده، وإزاحته نسبة من مدى القيم مش رقم ثابت بالبكسل.
- العمود السالب رقمه تحته مش فوقه.
- الرسم اللي كل قيمه صفر ما بيكتبش رقم على كل عمود: بيكتب «لا فروق» في النص بدل
  اتناشر صفر. الاختبارات: `test_a_chart_whose_values_are_all_zero_says_no_differences`،
  `test_show_values_puts_the_label_below_a_bar_that_hangs_below_zero`.

## 7. التصدير (مخطط له)

| الصيغة | المرحلة | ملاحظة |
|---|---|---|
| SVG / PNG | 12 | متجهي أولًا، نقطي عند الحاجة |
| PDF | 12 | للتقارير وأوراق العمل |
| HTML تفاعلي | 12 | نفس المواصفة، محرك مختلف |
| PowerPoint | 11/12 | عبر قالب |

## 8. ما لم يُنفَّذ بعد

| العنصر | الحالة | المرحلة |
|---|---|---|
| محرك رسم فعلي | لم يُنفَّذ | 12 |
| التحقق من تطابق `dataset_hash` وقت الرسم | لم يُنفَّذ | 12 |
| تصدير SVG/PDF/HTML | لم يُنفَّذ | 12 |
| قوالب حسب المهنة | لم يُنفَّذ | 12 |
