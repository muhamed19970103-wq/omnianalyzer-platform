# تسجيل مراجعة — معاينة الوحدات النقدية (MUS/PPS)

- **معرّف الحزمة:** sampling-mus
- **النوع:** sampling
- **الملف:** `src/omni/assurance/sampling.py`
- **الحالة:** unreviewed
- **راجعها:** —
- **معرّف المراجع:** —
- **تاريخ المراجعة:** —
- **بند A9:** «docs/signoff/: for every audit, tax, and sampling pack, a file listing the formula or procedure used, its reference, and its status (unreviewed / reviewed by <name> on <date>).»

## الصيغة أو الإجراء

- `reliability_factor(errors, confidence)`: معامل الموثوقية هو المتوسط `μ` اللي عنده
  `P(X ≤ errors) = 1 − confidence` لتوزيع بواسون، بيتحل بالتنصيف على
  `poisson_cdf` (مش منسوخ من جدول).
- `mus_sample(amounts, size, seed)`: القيم التراكمية بتتقسم إلى `size` فترة متساوية،
  ونقطة عشوائية واحدة بتتسحب جوه كل فترة، فالبند الأكبر من الفترة ممكن يتختار
  أكثر من مرة (مقصود).
- `mus_upper_limit(taints, interval)`: حد Stringer = الفترة × `factor(0)` + مجموع
  `(factor(i) − factor(i−1)) × taint_i`، والانحرافات مرتبة تنازليًا قبل الاستخدام.

## المرجع المستقل

الجدول المنزّل: `docs/sources/aicpa-mus-appendix-c.txt` (AICPA Audit Guide,
Appendix C، Table C-2 — صف «Ratio of Expected to Tolerable Misstatement = 0.00»:
3.00 و2.31 و1.90 و1.61 و1.39 و1.21 و1.05 و1.00 و0.70). الاختبار في
`tests/test_signoff_formulas.py` بيقرأ الصف من الملف المنزّل ويقارن كل عمود
بـ`reliability_factor(0, 1 − risk)` بفارق 0.005 (تقريب الجدول لخانتين).

## ما يثبته الاختبار وما لا يثبته

الاختبار يثبت أن الكود يطابق الصيغة المختارة، ولا يثبت أن الصيغة نفسها صحيحة.
الاختبار يثبت إن المعاملات المحسوبة تطابق الجدول المنزّل، وإن حد Stringer بيتحسب
من نفس المعاملات. ما لا يثبته: إن الجدول المنزّل هو النسخة الرسمية المطبوعة —
الملف منسوخ من نسخة على الشبكة (`viewpoint.pwc.com`)، ومكتوب في
`docs/audit-model.md` §12 كحدّ معلن.
