# تقرير المرحلة A6 — أمان الإضافات والمفاتيح

- **الفرع:** `lane-b-a6-a9` (متفرّع من `main` عند `c3b1954`)
- **التاريخ:** 2026-12-10
- **البند:** ADDENDUM A — A6

> A6) PLUGIN SECURITY AND KEYS (an ADR is required before implementation)
> - Python offers no secure isolation inside the same process. Anything called a
>   "sandbox" and relied on as a security boundary must run outside the process
>   (an isolated process using OS limits such as Windows Job Objects, or WASM),
>   with a written threat model and explicit limits on network, files, memory,
>   and time.
> - Document what the isolation protects against and what it does not. If a
>   plugin runs with the app's own privileges, call it "trusted" and do not
>   claim isolation.
> - Keys: no signing or license keys in the repository. Signing happens in CI
>   through secrets/OIDC. The app embeds only a public key for verification, with
>   a rotation and revocation mechanism, plus tests that reject expired,
>   tampered, and wrongly-signed files.

## سجل البنود

| ID | الاقتباس الحرفي | الملف | الاختبار | الرقم المقاس |
|---|---|---|---|---|
| A6-1 | «an ADR is required before implementation» | `docs/adr/0007-plugin-isolation-and-keys.md` | — (وثيقة) | 1 ADR |
| A6-2 | «must run outside the process (an isolated process using OS limits such as Windows Job Objects…)» | `src/omni/plugins/limits.py`, `src/omni/plugins/sandbox.py`, `src/omni/plugins/worker.py` | `tests/test_plugin_isolation.py` | 13 اختبار |
| A6-3 | «with a written threat model and explicit limits on network, files, memory, and time» | `docs/plugin-security.md` | `tests/test_plugin_isolation.py::test_the_declared_limits_are_the_ones_the_platform_enforces` | 1 |
| A6-4 | «Document what the isolation protects against and what it does not» | `docs/plugin-security.md` §2–§3، `omni.plugins.limits.NOT_ENFORCED` | `tests/test_plugin_isolation.py::test_a_report_names_both_the_limits_and_the_gaps` | 1 |
| A6-5 | «If a plugin runs with the app's own privileges, call it "trusted" and do not claim isolation.» | `docs/plugin-security.md` §3 (الحد المهم) | — (سياسة مكتوبة) | — |
| A6-6 | «no signing or license keys in the repository… The app embeds only a public key for verification» | `src/omni/licensing/keys.py` (قائم)، `tests/test_licensing_key_hygiene.py` | `tests/test_licensing_key_hygiene.py` | 5 اختبار |
| A6-7 | «with a rotation and revocation mechanism» | `src/omni/licensing/revocation.py`, `src/omni/licensing/verify.py`, `src/omni/licensing/gate.py` | `tests/test_licensing_revocation.py` | 14 اختبار |
| A6-8 | «plus tests that reject expired, tampered, and wrongly-signed files» | `tests/test_licensing.py` (قائم: منتهي/متعدّل/مفتاح غريب) + `tests/test_licensing_revocation.py` (قائمة متعدّلة/مفتاح غير موثوق/ملغى) | — | 3 حالات قديمة + 4 جديدة |

## الملفات

**جديدة:** `src/omni/plugins/limits.py`، `src/omni/licensing/revocation.py`،
`docs/adr/0007-plugin-isolation-and-keys.md`، `docs/plugin-security.md`،
`tests/test_plugin_isolation.py`، `tests/test_licensing_revocation.py`،
`tests/test_licensing_key_hygiene.py`، وهذا التقرير.

**معدّلة:** `src/omni/plugins/sandbox.py`، `src/omni/plugins/worker.py`،
`src/omni/plugins/__init__.py`، `src/omni/licensing/verify.py`،
`src/omni/licensing/gate.py`، `src/omni/licensing/models.py` (حالة `REVOKED` فقط)،
`src/omni/licensing/__init__.py`.

## الاختبارات: قبل / بعد

| المجموعة | قبل (`main`) | بعد |
|---|---|---|
| `test_plugins_sandbox` + `test_plugins_registry` + `test_plugins_extensions` + `test_licensing` + `test_architecture` | 443 | 445 |
| الملفات السبعة الجديدة | — | 93 |
| نفس الملفات الإتناشر | — | **540** |

سبب 443 ← 445: `test_architecture` بيتوسّع لكل وحدة، والوحدتين الجديدتين
(`limits.py`, `revocation.py`) ضافوا حالتين.

**أحمر قبل / أخضر بعد** (على شجرة `origin/main` مع نفس ملفات الاختبار):

```
$ cd /tmp/base && PYTHONPATH=src pytest tests/test_plugin_isolation.py tests/test_licensing_revocation.py …
ERROR tests/test_plugin_isolation.py        # لا يوجد omni.plugins.limits
ERROR tests/test_licensing_revocation.py    # لا يوجد RevocationState
$ pytest tests/test_licensing_key_hygiene.py tests/test_signoff_gate.py tests/test_signoff_formulas.py
1 failed, 41 passed
FAILED tests/test_licensing_key_hygiene.py::test_only_the_signing_side_reads_a_private_key
```

بعد التغيير: `540 passed`. ملفَّا `test_signoff_*` ما بقاوش يشتغلوا على `main`
وحده: بقوا بيقروا `config/reviewers.json` عن طريق `omni.assurance.reviewers`،
والاتنين مش موجودين هناك — وده أحمر-قبل مقصود في تقرير A9.

## مخرجات الأدوات

```
$ ruff check src/omni/plugins src/omni/licensing tests/test_plugin_isolation.py \
    tests/test_licensing_revocation.py tests/test_licensing_key_hygiene.py \
    tests/test_signoff_gate.py tests/test_signoff_formulas.py
All checks passed!

$ ruff format --check … (نفس الملفات)
22 files already formatted

$ mypy src/omni/plugins/ src/omni/licensing/
src/omni/core/licence.py:63: error: Cannot find implementation or library stub for module named "omni_build_flags"
Found 1 error in 1 file (checked 17 source files)
```

الخطأ الوحيد المتبقي في `src/omni/core/licence.py` **قائم قبل هذا العمل** (وحدة
`omni_build_flags` بتتولد وقت البيلد)، وهو خارج نطاقي. ملفاتي نضيفة.

## ما لم يُنفَّذ أو لم يُختبر

1. **مسار ويندوز (Job Object): لم يُختبر.** الكود مكتوب ومحمي بـ`# pragma: no cover`،
   وما اتشغّلش على ويندوز في هذه الجلسة (الجهاز لينكس، ودقائق Actions المجانية صفر
   في ديسمبر). الأمر اللي بيشغّله:
   `python -m pytest tests/test_plugin_isolation.py -q` على ويندوز، ومعاه
   `python -m pytest tests/test_plugins_sandbox.py -q`.
2. **السويت الكاملة (1570 اختبار): لم تُشغّل هنا.** البيئة دي مالهاش `PySide6` ولا
   `scipy`/`statsmodels` ولا `reportlab`. الأمر:
   `python -m pip install -e ".[dev]" && python -m pytest -q` على CI.
3. **الشبكة والقراءة من الملفات: مش مفروضة بالتصميم** ومعلنة في
   `NOT_ENFORCED`؛ الاختبار بيتحقق من الإعلان، مش من الفرض.
4. **حماية من ترجيع ساعة الجهاز: لسه مفيش** (مسجّلة قبل كده في
   `docs/licensing-model.md`).
5. **`docs/adr/README.md` (فهرس الـADR) محتاج سطر لـADR-0007.** الملف ملك
   منسّق الـlane، فما اتعدّلش من هنا.
6. **`docs/licensing-model.md` محتاج قسم للإلغاء والدوران.** الملف مش في نطاقي،
   والتوثيق الكامل موجود في `docs/plugin-security.md` §4 لحد ما يتحدّث.

## ملاحظة على «quote-check»

كل بند فوق مقتبس حرفيًا من ADDENDUM A كما وصلني في
`omni-prompt-21-addendum-a-verbatim.txt`، ومفيش بند في هذا التقرير مش مقتبس.
