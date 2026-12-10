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

الأسماء مش في الكود ولا في إعداد مقفول: `docs/signoff/reviewers.json` هو القائمة،
وكل تسجيل بيشاور على **معرّف** فيها (`reviewer-…`) مش على الاسم المكتوب. يعني تغيير
اسم أو إضافة خبير أو إيقافه ما بيلمسش كود.

**خطوة بخطوة:**

1. افتح `docs/signoff/reviewers.json`.
2. ضيف كائن في `reviewers` بالشكل:
   `{"id": "reviewer-<حروف-لاتينية>", "name_ar": "الاسم بالعربي", "name_en": "…", "active": true}`.
3. المعرّف ما بيتغيّرش بعد أول استخدام، لأن التسجيلات بتشاور عليه. لإيقاف خبير
   استخدم `"active": false` بدل ما تمسحه، فالتسجيلات القديمة تفضل مفهومة.
4. في تسجيل الحزمة: `الحالة: reviewed`، و`راجعها` الاسم، و`تاريخ المراجعة` بصيغة
   `YYYY-MM-DD`، و`معرّف المراجع` المعرّف من القائمة.
5. شغّل `pytest tests/test_signoff_reviewers.py tests/test_signoff_gate.py -q`.
   البوابة بترفض معرّف مش موجود أو غير نشط، وبترفض اسمًا مكتوبًا كلامًا حرًا مكان
   المعرّف.

**الحد المعلن:** الملف ده هو سطح التعديل المقصود اليوم، وبيتحقق منه الاختبار. البرنامج
نفسه لسه مابيقراش منه: مكانه الطبيعي بعد كده `config/reviewers.json` أو وحدة في
`src/omni/assurance/`، والاتنين خارج مسارات لين B ومحتاجين قرار من منسّق الريبو.
