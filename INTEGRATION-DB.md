# INTEGRATION-DB.md — موصلات قواعد البيانات: حارس الترخيص، الـCI، وتوثيق الحدود

الباتش ده مبني على `main` **بعد** طبقة التقوية اللي فيها (`_outside_quotes`،
`_write_marker`، `_WRITE_WORDS`، `scrub`، `pushdown_filter`، `ConnectionTest.warning`،
و`tests/test_connectors_hardening.py`). كل اللي فيه **زيادة** فوق `main`: مفيش حذف
ولا إعادة كتابة لأي دالة موجودة. الأرقام تحت متقاسة على الشجرة المدموجة.

## 1. الملفات الجديدة (7)

| الملف | السطور | الغرض |
|---|---|---|
| `src/omni/connectors/licensing.py` | 223 | حارس الترخيص: `DatabaseImportGuard`، `ConnectorNotLicensedError` (`OMNI-CON-080`)، التركيب من البيئة، `using_guard`. |
| `tests/test_connectors_licensing.py` | 360 | 27 اختبار: الافتراضي بيرفض، SQLite مسموح، professional/enterprise بيفتحوا، trial/standard/منتهي/معدّل/مفقود/مفتاح غير موثوق بيترفضوا، والكونيكتور بيسأل قبل السايفر. |
| `tests/test_connectors_guard_limits.py` | 202 | 186 اختبار بيوثّقوا حارس النص الفعلي: اللي بيتمنع، اللي بيعدي، والثغرات المعروفة. |
| `tests/seed_connector_servers.py` | 124 | بينشئ جدول `transactions` بـ3 مبالغ عشرية على أي سيرفر متصدّر DSN بتاعه (PostgreSQL وMySQL). |
| `.github/workflows/connectors-db.yml` | 117 | جوب CI على `postgres:16` و`mysql:8.0` حقيقيين. |
| `.github/workflows/connectors-db-extra.yml` | 106 | جوب جاهز لـSQL Server وOracle، تشغيل يدوي بس، **لم يُشغَّل**. |
| `docs/connectors-guard-limits.md` | 120 | توثيق حدود حارس النص وحارس الجلسة والإثبات، وملخص عربي في الآخر. |

## 2. التعديلات على ملفات `main` (زيادة فقط)

`git diff --numstat` لكل ملف، والشجرة اللي فوقها `main`:

```
   3 +    0 -  src/omni/connectors/dbapi.py            (سطر استيراد + حقل licence_guard + استدعاء require قبل استيراد السايفر)
   3 +    0 -  src/omni/connectors/engines.py          (استيراد + بارامتر licence_guard + تمريره)
  16 +    0 -  src/omni/connectors/__init__.py         (استيراد وتصدير أسماء الحارس)
   7 +    0 -  tests/test_connectors_engines.py        (fixture بيركّب حارس مانح)
   7 +    0 -  tests/test_connectors_types.py          (نفس الـfixture)
   6 +    0 -  tests/test_connectors_integration.py    (نفس الـfixture)
   7 +    0 -  tests/test_connectors_hardening.py      (نفس الـfixture)
---------
  49 +    0 -  الإجمالي على ملفات main
```

الـfixture في الملفات الأربعة ضرورية لأن `main` مابيعرفش حارس الترخيص، واختباراته
بتفتح كونيكتورات سيرفر على طول. الحارس عنده ملف اختبار خاص بيه.

## 3. حارس الترخيص

- الميزة `Feature.CONNECTORS` من `omni.licensing`، وهي في `EDITION_FEATURES`
  لـ`professional` و`enterprise` بس. SQLite مستثنى.
- الافتراضي بدون ترخيص = إصدار مفتوح مابيمنحش حاجة، فمحرك سيرفر بيترفض **قبل**
  استيراد السايفر وقبل أي اتصال، برسالة عربية وكود `OMNI-CON-080`.
- نقطة الإنفاذ: `DbapiConnector.__post_init__` (سطر واحد قبل `import_driver`) +
  `create_connector(..., licence_guard=...)`. `check_connection()` بترجّع
  `ok=False` ورسالة الترخيص بدل traceback.
- التركيب: `install_guard()`، `guard_from_environment()` (`OMNI_LICENCE_FILE`،
  `OMNI_LICENCE_KEYS`)، `reset_guard()`، `using_guard()`.
- **الربط المتبقي في التطبيق** (خارج نطاقي): `install_guard(guard_from_environment())`
  عند بدء التشغيل في `cli/main.py` أو `ui/app.py`.

## 4. الـCI

- `connectors-db.yml`: خدمة `postgres:16` و`mysql:8.0` مع health checks، تثبيت
  `psycopg[binary]` و`PyMySQL`، سيدر، اختبارات الوحدة، ثم
  `-k "postgres or mysql"` بفحص "مفيش skip" (14 اختبار متوقع). بيشتغل بس على
  تغييرات الموصلات.
- `connectors-db-extra.yml`: نفس الشيء لـSQL Server (`mcr.microsoft.com/mssql/server:2022-latest`)
  وOracle (`gvenzl/oracle-free:23-slim`) مع تركيب `msodbcsql18`، ومشغّله الوحيد
  `workflow_dispatch`.
- **الـCI مش دليل حاليًا**: GitHub Actions موقوف على الريبو بحد إنفاق، فالجوبين
  لم يُشغَّلا. الدليل الحقيقي هو تشغيل PostgreSQL محليًا (القسم 7).

## 5. حدود حارس النص

مكتوبة بالتفصيل في `docs/connectors-guard-limits.md` ومثبتة في
`tests/test_connectors_guard_limits.py`. الخلاصة: حارس النص بيرفض التعليقات،
والاستعلام التاني، وأي كلمة كتابة برّه النصوص والأسماء (`into`, `returning`,
`analyze`, DML، DDL، `lock`, `set`, `commit`…). اللي بيعدي: `nextval()`، والدوال
اللي بتكتب جوه جلستها، والقراءات الطويلة. الضمان الحقيقي هو login بصلاحية
`SELECT` بس، وحارس الجلسة على المحرك، و`pushdown_filter` لأي قيمة جاية من المستخدم.

## 6. SQL Server وOracle: لم يُشغَّلوا على سيرفر حقيقي

**14 اختبار تكامل (7 لكل محرك) لم تُشغَّل ولا مرة على سيرفر حقيقي.** صفر تشغيل،
ومفيش `pyodbc` ولا `oracledb` مثبّتين، ومفيش `OMNI_DB_SQLSERVER_DSN` ولا
`OMNI_DB_ORACLE_DSN` في أي بيئة اشتغل فيها الكود.

متثبت بالـfake driver بس: بناء Connection String واكتشاف نسخة ODBC، تصنيف الرفض
(`229/230/262/297/300` و`3906/3902/3903`، و`ORA-01456`)، `SET TRANSACTION READ ONLY`
وإعادة تسليحها بعد rollback، استعلامات الكتالوج، وخرائط الأنواع (`MONEY`,
`SMALLMONEY`, `NUMBER`).

محتاج سيرفر حقيقي: هل pyodbc بيعمل stream فعلي مع نسخة الـODBC، هل السيرفر بيقبل
الـConnection String بتاعنا (TLS 18)، وهل تسلسل rollback/rearm بتاع Oracle بيعيش
في جلسة حقيقية.

## 7. نتائج الاختبارات على الشجرة المدموجة

البيئة: Python 3.12.16، pyarrow 19.0.1، pytest 9.2.0.

```
$ pytest tests/test_connectors_hardening.py tests/test_connectors_licensing.py \
    tests/test_connectors_guard_limits.py -q
276 passed in 0.49s
```

```
$ pytest tests/test_connectors_engines.py tests/test_connectors_types.py \
    tests/test_connectors_profiles.py tests/test_connectors_secrets.py \
    tests/test_connectors_licensing.py tests/test_connectors_guard_limits.py \
    tests/test_connectors_hardening.py tests/test_connectors_integration.py \
    tests/test_connectors_sql.py tests/test_architecture.py -q
789 passed, 28 skipped in 1.63s
```

الـ28 skipped هي اختبارات التكامل لأربعة محركات (مفيش DSN في البيئة).

```
$ MYPYPATH=src mypy --strict src/omni/connectors
Success: no issues found in 13 source files
$ ruff check src/omni/connectors
All checks passed!
```

**ملاحظة على التنسيق:** `ruff format --check src/omni/connectors` بيقول إن 9 ملفات
من ملفات `main` نفسها "would be reformatted" بأداة ruff في البيئة دي. ماعدّلتش
تنسيقها، لأن ده هيبقى diff كبير مالوش علاقة بالتغيير. الملفات الجديدة اللي أنا
ضفتها منسّقة.

**تشغيل حقيقي على سيرفر:** PostgreSQL 16.2 محليًا، `-k postgres` طلّع
`7 passed` بصفر skips بعد تشغيل `tests/seed_connector_servers.py`.
