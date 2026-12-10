# بوابات توقيع الخبراء — Sign-off gates

كل حزمة تدقيق أو ضريبة أو معاينة لها ملف هنا. الملف بيقول: الصيغة أو الإجراء
المستخدم، مرجعه المستقل، وحالته. الحالة واحدة من:

- `unreviewed` — مفيش خبير راجعها. أي رقم خارج منها لازم يظهر في الواجهة والتقارير
  كـ«غير معتمد».
- `reviewed` — راجعها شخص بالاسم في تاريخ مكتوب.

## البند الحرفي

> A9) DOMAIN-EXPERT SIGN-OFF GATES
> - docs/signoff/: for every audit, tax, and sampling pack, a file listing the
>   formula or procedure used, its reference, and its status (unreviewed /
>   reviewed by <name> on <date>).
> - Tests must show that the code equals the chosen formula, and must state
>   explicitly that this does NOT prove the formula itself is correct. Use an
>   independent reference for each formula (a published reference or a second
>   implementation). If unsure, say so.

## القاعدة الحاكمة

الاختبار يثبت أن الكود يطابق الصيغة المختارة، ولا يثبت أن الصيغة نفسها صحيحة.

المرجع إما نسخة منشورة منزّلة في `docs/sources/` (ومربوطة بالبصمة)، أو تنفيذ ثانٍ
مستقل مكتوب في `tests/test_signoff_formulas.py`. المرجع اللي ما اتحققش منه
مكتوب صريح «لم يُتحقق» وما بيتحسبش كمرجع.

## الفهرس الآلي

`docs/signoff/index.json` هو المصدر الوحيد للقائمة. `tests/test_signoff_gate.py`
بيفشل لو:

1. حزمة في الشجرة (وحدة في `src/omni/assurance/` أو حزمة قواعد في `config/packs/`)
   مش موجودة في الفهرس؛
2. ملف تسجيل ناقص بند، أو معرّفه أو ملفه مش مطابق للفهرس؛
3. حالة `reviewed` بلا اسم أو بلا تاريخ؛
4. جملة «الاختبار يثبت... ولا يثبت...» مش موجودة.

## قائمة الخبراء (بيانات قابلة للتعديل)

الأسماء مش في الكود: القائمة ملف إعداد بيقراه البرنامج، وكل تسجيل بيشاور على
**معرّف** فيها (`reviewer-…`) مش على الاسم المكتوب. تغيير اسم أو إضافة خبير أو
إيقافه ما بيلمسش كود، وما بيكسرش تسجيلًا قديمًا.

**المصدر الواحد:** `config/reviewers.json`. القارئ والحافظ في
`src/omni/assurance/reviewers.py`، والشاشة اللي بتعدّل منه في
`src/omni/ui/shell/reviewers_screen.py`، والبوابة (`tests/test_signoff_gate.py`)
بتقرا من نفس القارئ — فمفيش نسخة تانية تتفرّق عن اللي المستخدم بيعدّله.

**من الشاشة (من غير ملف ولا أمر):**

1. افتح شاشة «الخبراء المعتمدون» من البرنامج.
2. لإضافة خبير: اكتب الاسم في «اسم الخبير الجديد» (والإنجليزية لو حبيت)، واضغط
   «إضافة خبير». المعرّف بيتولّد لوحده وبيظهر في أول عمود.
3. لتغيير اسم: اضغط على خانة الاسم في الجدول واكتب الاسم الجديد. المعرّف زي ما هو.
4. لإيقاف خبير: شيل علامة الصح من عمود «نشط». ما بيتحذفش: اللي وقّع بيه يفضل معروفًا.
5. كل تعديل بيتحفظ في `config/reviewers.json` في لحظته، والسطر الأخير بيقول اتحفظ فين.

**من الملف (لو الشاشة مش متاحة):** عدّل `config/reviewers.json` مباشرة — نفس
الشكل، ونفس التحقق — وشغّل
`pytest tests/test_signoff_reviewers.py tests/test_signoff_gate.py -q`.

**في تسجيل الحزمة:** `الحالة: reviewed`، و`راجعها` الاسم، و`تاريخ المراجعة`
بصيغة `YYYY-MM-DD`، و`معرّف المراجع` المعرّف من القائمة. البوابة بترفض معرّفًا
مش موجود أو موقوفًا، وبترفض اسمًا مكتوبًا كلامًا حرًا مكان المعرّف، وبتشترط إن
الاسم المطبوع يكون نفسه اللي المعرّف بيشاور عليه.

**فين الملف:** التعديل بيتحفظ في ملف المستخدم جوه مجلد حالة البرنامج
(`%LOCALAPPDATA%\OmniAnalyzer\reviewers.json` على ويندوز، أو
`$XDG_STATE_HOME/OmniAnalyzer/reviewers.json`، و`OMNI_STATE_DIR` بيغيّره). النسخة
اللي بتتسلّم مع البرنامج `config/reviewers.json` وبتُقرأ لحد أول تعديل.

**الحد المعلن:** الشاشة نفسها مالهاش مدخل في شريط التنقّل؛ تركيبها في
`src/omni/ui/shell/controller.py` (خارج نطاق lane B) وتجميلها لوكيل الواجهة.
