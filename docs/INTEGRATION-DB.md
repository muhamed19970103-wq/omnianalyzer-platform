# INTEGRATION-DB.md — موصلات قواعد البيانات الحقيقية

الجزء ده يضيف أربعة موصلات قراءة فقط لقواعد بيانات حقيقية (SQL Server،
PostgreSQL، MySQL/MariaDB، Oracle) جانب موصل SQLite الموجود، بنفس عقد
`omni.connectors.base` بالحرف: `tables()`، `batches()`، `read_only_proof()`،
ومصنع مسجّل في `CONNECTORS`.

**نطاق التسليم:** كل الملفات الجديدة جوّه `src/omni/connectors/` و`tests/`،
والتعديل الوحيد على ملف موجود هو `src/omni/connectors/__init__.py` (إضافي فقط:
تصدير الأسماء الجديدة + تسجيل الموصلات). لا واجهة، ولا `pyproject.toml`، ولا
`imports/service.py` اتغيّروا. أي تعديل مطلوب فيهم مكتوب تحت بالاسم ورقم السطر،
ولم يُنفَّذ.

---

## 1. الملفات الجديدة

| الملف | السطور | الغرض |
|---|---|---|
| `src/omni/connectors/dbapi.py` | 1180 | الأساس المشترك: `DriverSpec`، `LogicalType`/`TypeMap` (خريطة الأنواع إلى Arrow)، `DbapiConnector` (streaming، allowlist، proof)، تحويل القيم، اقتباس المعرّفات، `Dialect`. |
| `src/omni/connectors/postgres.py` | 323 | PostgreSQL عبر `psycopg`/`psycopg2`: جلسة `READ ONLY` مقروءة رجوعًا من السيرفر، كيرسور مُسمّى للـstreaming، SQLSTATE 25006، خطط `EXPLAIN`. |
| `src/omni/connectors/mysql.py` | 334 | MySQL/MariaDB عبر `PyMySQL`: `SSCursor` غير مُخزَّن، `SET SESSION TRANSACTION READ ONLY` + قراءة `@@session.transaction_read_only`، خطأ 1792. |
| `src/omni/connectors/sqlserver.py` | 350 | SQL Server عبر `pyodbc` أو `python-tds`: بناء Connection String، اكتشاف نسخة ODBC المثبّتة، والاعتراف بأن السيرفر مالوش جلسة read-only (الرفض من الصلاحيات). |
| `src/omni/connectors/oracle.py` | 323 | Oracle عبر `oracledb` thin: `SET TRANSACTION READ ONLY` + إعادة تسليحها بعد كل rollback، ORA-01456، `all_tables`/`all_tab_columns`. |
| `src/omni/connectors/profiles.py` | 324 | `ConnectionProfile` (بلا حقل كلمة سر)، `PROFILE_FIELDS` كوصف بيانات لنموذج الواجهة، `parse_options`، `profile_from_url`. |
| `src/omni/connectors/secrets.py` | 207 | `SecretStore`: مخزن مشفّر AES-256-GCM على القرص (مفتاح في ملف مستقل بصلاحية 0600)، التشفير مربوط بالمرجع (AAD). |
| `src/omni/connectors/engines.py` | 236 | ربط الأربعة في `CONNECTORS`، `driver_status()`، `check_connection()` (اختبار الاتصال)، `create_connector()`. |
| `tests/fake_drivers.py` | 498 | درايفر مزيّف: اتصال، كيرسور بـ`description` و`fetchmany`، كتالوج للاستعلامات، وسيرفر يرفض الكتابة بنفس طريقة كل محرك. |
| `tests/test_connectors_engines.py` | 107 اختبار | الاتصال، الحرّاس، القراءة، الحدود، الـproof، اختبار الاتصال، بناء الـDSN. |
| `tests/test_connectors_types.py` | 83 اختبار | خرائط الأنواع لكل محرك، دقة الـDecimal، تحويل القيم وحالات الرفض. |
| `tests/test_connectors_profiles.py` | 24 اختبار | الملف الشخصي، نموذج الواجهة، الخيارات، Connection URL. |
| `tests/test_connectors_secrets.py` | 19 اختبار | المخزن المشفّر: لا نص صريح، صلاحيات، مفتاح غلط، تبديل مدخل. |
| `tests/test_connectors_integration.py` | 28 اختبار (7 × 4 محركات) | تكامل حقيقي، يعمل فقط لو متغير بيئة فيه DSN. |

## 2. الملف المعدَّل الوحيد

`src/omni/connectors/__init__.py` — إضافي فقط:
- سطر 14: `from omni.connectors import engines as _engines` (يُسجّل الموصلات الأربعة).
- سطر 51 وما بعده (`__all__`): تصدير `DbapiConnector`, `DriverUnavailableError`, `LogicalKind`, `LogicalType`,
  `DecimalPrecisionError`, `ValueCoercionError`, `ConnectionProfile`, `Engine`,
  `PROFILE_FIELDS`, `DEFAULT_PORTS`, `ENGINE_LABELS_AR`, `profile_from_url`,
  `SecretStore`, `SecretStoreError`, `DIALECTS`, `SERVER_ENGINES`, `DriverStatus`,
  `ConnectionTest`, `create_connector`, `driver_status`, `check_connection`.

مفيش أي تغيير في `base.py` أو `sql.py` أو `erp.py` (مقارنة بايت-ببايت مع
المصدر الأصلي: متطابقة).

## 3. تعديلات مطلوبة في ملفات موجودة (لم تُنفَّذ)

### 3.1 `pyproject.toml` — بعد السطر 60 (`ml = [...]`)

```toml
# The four server drivers are optional: a clean install still opens the app and
# the connection screen says, in Arabic, which package to install.
db-postgres = ["psycopg[binary]>=3.1,<4"]
db-mysql = ["PyMySQL>=1.1,<2"]
db-sqlserver = ["pyodbc>=5.1,<6"]
db-oracle = ["oracledb>=2.2,<4"]
db = ["psycopg[binary]>=3.1,<4", "PyMySQL>=1.1,<2", "pyodbc>=5.1,<6", "oracledb>=2.2,<4"]
```

وفي بلوك `[[tool.mypy.overrides]]` (يبدأ عند السطر 265) يُضاف:

```toml
[[tool.mypy.overrides]]
# The optional database drivers ship no stubs; the connector talks to them
# through a DB-API boundary that is typed on our side.
module = ["pyodbc.*", "oracledb.*", "psycopg.*", "psycopg2.*", "pymysql.*", "pytds.*"]
ignore_missing_imports = true
```

### 3.2 `docs/connectors-model.md` — السطور 89-93

استبدل الفقرة التي تقول «Only SQLite is implemented» بالنص التالي:

```markdown
- Four server engines are implemented: PostgreSQL, MySQL/MariaDB, SQL Server and
  Oracle (thin mode). Each one's read-only proof has run only against the fake
  driver in `tests/fake_drivers.py`; no real server has been measured yet, so the
  integration tests in `tests/test_connectors_integration.py` skip until a DSN is
  exported. SQL Server has no engine-level read-only session: the proof reports
  what the login was allowed to do, and a `db_datareader` login is the deployment
  requirement.
```

### 3.3 `src/omni/core/errors.py` — السطر 154 (نهاية `SPECS`)

الأكواد الجديدة غير مسجّلة في التصنيف المركزي (التسجيل اختياري، والموصلات
الحالية كلها كذلك). لو أردت تسجيلها، فهذه هي:

| الكود | المعنى |
|---|---|
| `OMNI-CON-030` | درايفر غير مثبّت (رسالة عربية + أمر التثبيت) |
| `OMNI-CON-031` | تعذّر الاتصال بالسيرفر |
| `OMNI-CON-032` | السيرفر رفض استعلام قراءة |
| `OMNI-CON-033` | قيمة عشرية لا تنسجم مع عمودها بلا فقد أرقام |
| `OMNI-CON-034` | قيمة لا يمكن تمثيلها في نموذج القيم |
| `OMNI-CON-035` | قائمة بارامترات فارغة |
| `OMNI-CON-036` | معرّف (اسم جدول/عمود) غير صالح |
| `OMNI-CON-037` | عمود عشري بلا precision/scale |
| `OMNI-CON-038` | الموصل والملف الشخصي لمحركين مختلفين |
| `OMNI-CON-039` | الموصل غير مفتوح |
| `OMNI-CON-040` | محرك غير معروف في الملف الشخصي |
| `OMNI-CON-041` | منفذ خارج المدى |
| `OMNI-CON-042` | ملف SQLite بلا مسار |
| `OMNI-CON-043` | خيارات الاتصال ليست خريطة |
| `OMNI-CON-044` | خيار اتصال بلا اسم |
| `OMNI-CON-045` | scheme غير معروف في Connection URL |
| `OMNI-CON-050..059` | أخطاء مخزن الأسرار |
| `OMNI-CON-060..062` | أخطاء ربط المحركات (DSN، حارس لم يُقبل) |

### 3.4 شاشة الاتصال في الواجهة (ملف جديد + نقاط ربط)

المنطق كله جاهز في `omni.connectors`، والناقص هو الرسم فقط:

1. **ملف جديد** `src/omni/ui/connections.py`: حوار `QDialog` يبني حقوله من
   `omni.connectors.PROFILE_FIELDS` (لكل `FieldSpec`: `label_ar`، `kind`،
   `required`، `default`)، ويستخدم:
   - `SecretStore.open(<project>/.omni/secrets.json, <project>/.omni/secrets.key)`
     لحفظ كلمة السر، والبروفايل يحمل `secret_ref` فقط؛
   - `check_connection(profile, secret_store=store)` لزر «اختبار الاتصال»
     (يرجع `ConnectionTest` فيه `ok`، `server_version`، `guards`، `error`)؛
   - `create_connector(profile, secret_store=store)` للفتح الفعلي.
2. **`src/omni/ui/shell/import_screen.py` — بعد السطر 104**: زر «من قاعدة بيانات»
   بجانب منتقي الملفات، يفتح الحوار، ثم يستخدم
   `connector.tables()` لملء قائمة الجداول و`connector.batches(connector.select_all(table))`
   للقراءة.
3. **`src/omni/ui/window.py` — السطر 123**: مسار الاستيراد الحالي يبني
   `ImportRequest(target, ...)` من ملف؛ المصدر الجديد يحتاج فرعًا يبني الطلب من
   موصل بدل مسار ملف.
4. **رسالة الدرايفر الناقص**: `DriverUnavailableError.message` عربية جاهزة
   (فيها أمر `pip install`)؛ تُعرض في `QMessageBox.warning` كما هي.

## 4. أوامر التثبيت

```bash
pip install "psycopg[binary]>=3.1,<4"   # PostgreSQL
pip install "PyMySQL>=1.1,<2"           # MySQL / MariaDB
pip install "pyodbc>=5.1,<6"            # SQL Server (+ ODBC Driver 18 على ويندوز)
pip install "oracledb>=2.2,<4"          # Oracle thin mode، بلا Instant Client
# أو الكل مرة واحدة:
pip install -e ".[db]"
```

ملاحظات:
- **SQL Server**: `pyodbc` محتاج ODBC Driver مثبّت على الجهاز؛ الموصل يختار
  الأحدث الموجود من (`18`, `17`, `13`, `SQL Server Native Client 11.0`, `FreeTDS`)
  ويسمح بتحديده بـ`odbc_driver=...` في الخيارات. البديل `python-tds` مدعوم
  (`pip install python-tds`) ويُستخدم تلقائيًا لو `pyodbc` غايب.
- **Oracle**: الوضع thin لا يحتاج أي مكتبات Oracle على الجهاز.

## 5. عقد الاستخدام (كما هو مُنفَّذ)

```python
from omni.connectors import ConnectionProfile, SecretStore, check_connection, create_connector

store = SecretStore.open(".omni/secrets.json", ".omni/secrets.key")
profile = ConnectionProfile(engine="postgres", host="db", database="shop", user="reader")
store.put(profile.secret_slot(), "…")  # كلمة السر هنا فقط
profile = profile.with_secret(profile.secret_slot())

check_connection(profile, secret_store=store).to_dict()
with create_connector(profile, secret_store=store) as connector:
    tables = connector.tables()  # بلا COUNT(*) إلا لو count_rows=True
    proof = connector.read_only_proof()  # proof.enforced == True أو تفسير
    for batch in connector.batches(connector.select_all("transactions"), batch_size=50_000):
        ...  # pyarrow.RecordBatch
    connector.batches("SELECT * FROM t WHERE id = %s", params=[7])  # بارامترات، لا نص
```

- الاستعلامات البارامترية: `connector.placeholders(n)` يرجّع صيغة الدرايفر
  (`%s` أو `?` أو `:1`)، والقيم تُمرَّر في `params` ولا تُركَّب في النص أبدًا.
- أسماء الجداول/الأعمدة تُقتبس بـ`quote_identifier` (مضاعفة علامة الاقتباس، ورفض
  أكثر من جزئين أو محرف تحكّم).

## 6. نتائج تشغيل الاختبارات

البيئة: Python 3.12.16، pyarrow 19.0.1، pytest 9.2.0.

```
$ python -m pytest tests/test_connectors_engines.py tests/test_connectors_types.py \
    tests/test_connectors_profiles.py tests/test_connectors_secrets.py \
    tests/test_connectors_integration.py -q
233 passed, 28 skipped in 0.88s
```
الـ28 المتخطّاة هي اختبارات التكامل (7 لكل محرك) لأن مفيش DSN في البيئة.

```
$ python -m pytest tests/test_connectors_sql.py tests/test_erp.py tests/test_architecture.py -q
289 passed
```
موصل SQLite القائم وتوافق الطبقات لم يتأثروا.

الحزمة كاملة (153 ملف اختبار، مقسّمة على دفعات بسبب حد زمن الأمر):

| الدفعة | النتيجة |
|---|---|
| 1-38 | 721 passed |
| 39-76 | 732 passed، 29 skipped، **1 failed** |
| 77-115 | 494 passed، 1 skipped |
| 116-134 | 199 passed، 1 skipped |
| 135-144 | 87 passed، 2 skipped |
| 145-153 | 132 passed، 1 skipped |

**الإجمالي: 2365 passed، 34 skipped، 1 failed.**

الفشل الوحيد `tests/test_extract_pipeline.py::test_unruled_table_is_detected_without_rules`
موجود في المصدر الأصلي قبل أي تعديل (شغّلته على نسخة نظيفة من نفس الكوميت:
`1 failed, 10 passed, 1 skipped`)، وهو في مسار OCR/الجداول، مش في الموصلات.

فحوص الجودة على الملفات الجديدة:
```
$ ruff check src/omni/connectors tests/fake_drivers.py tests/test_connectors_*.py
All checks passed!
$ ruff format --check …            → 19 files already formatted
$ mypy --strict src/omni/connectors
Success: no issues found in 12 source files
```

## 7. ما لم يُختبر، ولماذا

1. **مفيش سيرفر حقيقي على الجهاز.** كل الاختبارات بدرايفر مزيّف يقلّد كل محرك.
   الـ28 اختبار تكامل جاهزة وتشتغل بأمر واحد:
   ```bash
   OMNI_DB_POSTGRES_DSN=postgresql://reader:secret@localhost:5432/shop \
   python -m pytest tests/test_connectors_integration.py -q
   ```
   (ونفس الشيء `OMNI_DB_MYSQL_DSN`, `OMNI_DB_SQLSERVER_DSN`, `OMNI_DB_ORACLE_DSN`).
2. **SQL Server مالوش جلسة read-only على مستوى السيرفر.** الحماية: allowlist +
   rollback لكل probe + تسجيل حقيقي لما السيرفر سمح بيه. الاختبار يثبت إن
   `enforced=False` في الحالة دي، و`True` لما اللوجين `db_datareader` (خطأ 229).
3. **DDL مبيتفحصش على MySQL وOracle وSQL Server** عن قصد: DDL بيعمل commit ضمني
   هناك، وprobe ممكن يسيّب جدول وراه. الاتنين متغطّيين باختبار إن الـallowlist
   بيرفضهم قبل ما يوصلوا للسيرفر. على PostgreSQL الستة أنواع (insert/update/
   delete/create/alter/drop) بتتفحص وبتترفض بـ25006.
4. **خطة التنفيذ (pushdown plan)** على SQL Server بتحتاج `SET SHOWPLAN_XML`؛ لو
   السيرفر رفضها، `pushdown()` بيرجّع `plan unavailable: …` بدل ما يفشل.
5. **الواجهة** لم تُعدَّل (خارج النطاق): الحقول والاختبار والمخزن جاهزين كعقد في
   القسم 3.4، والرسم نفسه لسه مطلوب.
