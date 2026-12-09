# Connector guard limits: what the text guard stops, and what it does not

A connector has four layers between a caller and a write on the server. Only the
first reads the SQL text, and it is the one people assume does more than it does.
This page states what each layer covers, with the test that pins every claim:
`tests/test_connectors_guard_limits.py` for the rule, and
`tests/test_connectors_hardening.py` for the injection cases.

1. **The text guard** (`DbapiConnector._assert_select`, with `_outside_quotes` and
   `_write_marker`). One statement, no comment, no writing word, scanned outside
   string literals and quoted names. Refuses locally, before a driver sees it.
2. **The licence guard** (`omni.connectors.licensing`). Decides whether an import
   from a server database may happen at all. Not about writes; see section 8 of
   `INTEGRATION-DB.md`.
3. **The session guard** (`Dialect.guard`, applied at open time). The engine's own
   read-only transaction or privilege model, with the applied setting read back.
4. **The proof** (`DbapiConnector.read_only_proof`). Real write statements sent to
   the open connection, each rolled back, with the engine's refusal recorded.

## 1. The rule the text guard applies

`_assert_select(query)` returns the statement with trailing semicolons removed, or
raises. Three checks, in this order:

| Check | Refusal code | What it means |
| --- | --- | --- |
| No `;` left outside quotes | `OMNI-CON-016` | More than one statement in one string |
| First word, lowercased, in `{select, with, explain}` | `OMNI-CON-017` | Not a read statement |
| No comment and no writing word outside quotes | `OMNI-CON-017` | A write, a lock or a comment hidden inside a read |

The scan blanks out string literals and quoted names first (`_outside_quotes`), so
a value that merely contains a keyword is still a read. Then it looks for `--`,
`/*`, `*/`, `#`, and for any word in `_WRITE_WORDS`: `into`, `returning`,
`analyze`, `insert`, `update`, `delete`, `merge`, `drop`, `alter`, `create`,
`truncate`, `grant`, `revoke`, `exec`, `execute`, `call`, `copy`, `replace`,
`lock`, `vacuum`, `set`, `begin`, `commit`, `rollback`.

Caller text reaches the guard in `batches`, `count` and `stream_totals`. The
catalogue queries behind `tables`, `describe` and `pushdown` are built by the
connector from quoted identifiers, and identifiers are quoted by doubling the
quote character with at most two parts (schema and table).

## 2. What it stops

Every case below is a test in this repository, on all four engines.

| Form | Why it is refused |
| --- | --- |
| `DELETE`, `INSERT`, `UPDATE`, `MERGE`, `DROP`, `TRUNCATE`, `CREATE`, `ALTER`, `GRANT`, `REVOKE`, `CALL`, `EXEC`, `COPY`, `SET`, `LOCK`, `VACUUM`, `ANALYZE`, `VALUES`, `TABLE`, `COMMIT`, `BEGIN` | the head word is not a read |
| `SELECT * INTO backup FROM t` | `into` outside quotes |
| `SELECT * FROM t FOR UPDATE` | `update` outside quotes |
| `EXPLAIN ANALYZE SELECT ...` | `analyze` outside quotes |
| `WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x` | `delete` and `returning` outside quotes |
| `SELECT 1 -- hidden`, `SELECT 1 /* hidden */`, `SELECT 1 # hidden` | a comment marker |
| `SELECT 1; SELECT 2`, `SELECT 1;DROP TABLE t` | a second statement |
| the empty string | not a read statement |

One trailing semicolon is trimmed, so `SELECT 1;` is accepted as one statement.

## 3. What it lets through, and which layer covers it

| Statement that passes | Why it can write | Covered by |
| --- | --- | --- |
| `SELECT nextval('t_id_seq')` | advances a sequence | **Not covered on purpose.** The text guard does not try to detect it; a `SELECT`-only login is the real answer |
| `SELECT some_function()` | the function body may write in its own session | **Not covered.** No function body is inspected |
| `SELECT pg_sleep(600)` | a long read is not a write | **Not covered.** There is no statement timeout in this layer |
| a filter value pasted into `pushdown(table, where)` | `where` is text | `pushdown` refuses a comment, a second statement or a writing word, and `pushdown_filter(table, column, op, value)` is the path for anything that comes from a user or a file: the column is quoted as a name and the value travels as a parameter |

So the honest summary: the text guard stops an accidental or naive write, and it
stops it cheaply and locally. It is not a sandbox. A caller who can send
arbitrary SQL and wants to write will find one of the rows above.

## 4. The session guard, engine by engine

| Engine | What is applied | What the engine answers | Read back |
| --- | --- | --- | --- |
| PostgreSQL | `SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY` | SQLSTATE `25006` | `SHOW default_transaction_read_only` |
| MySQL / MariaDB | `SET SESSION TRANSACTION READ ONLY` | error `1792` (also `1290`, `1836`) | `SELECT @@session.transaction_read_only`, `@@tx_read_only` as the legacy fallback |
| Oracle | `SET TRANSACTION READ ONLY` | `ORA-01456` | the transaction mode, as the driver reports it |
| SQL Server | nothing at engine level: there is no read-only session | error `229` (also `230`, `262`, `297`, `300`) when the login is `db_datareader` only; `3906`, `3902`, `3903` for a read-only database | none, so `ConnectionTest.warning` says so when a probe write is accepted |

SQL Server is the exception that matters: with a login that can write, no session
setting stops it. `check_connection()` returns `ok=True` and a warning naming
`db_datareader`, and `read_only_proof()` reports `enforced=False` when the write
succeeded. That is the truthful answer, and the screen shows it.

## 5. What the proof proves, and what it does not

`read_only_proof` runs `INSERT`, `UPDATE` and `DELETE` against a real column of a
real table on all four engines, and additionally `CREATE TABLE`, `ALTER TABLE` and
`DROP TABLE` on PostgreSQL only. DDL is skipped elsewhere on purpose: MySQL and
Oracle commit implicitly around DDL, so a probe could leave an object behind even
when the write was refused afterwards.

A refusal counts only when it is the engine's own read-only signal. A statement
that fails because a column is missing, or because the table does not exist, is
recorded as unproven rather than as enforcement. So a green proof means "this
engine refused these writes with its read-only answer, and said so", not "this
connection cannot write".

## 6. What to rely on in production

1. **Give the login `SELECT` only.** That is the only guarantee that survives the
   gaps in section 3, and it costs nothing.
2. **Do not hand end users a SQL box.** The connector is built for a named table
   or a query the product itself composed, and the guard is sized for that.
3. **Read the proof and the warning, do not assume them.** Both are reported per
   connection.
4. **Keep the licence guard separate.** It decides whether an import may happen at
   all, not whether a statement may write.

## 7. ملخص عربي

- **حارس النص** بيقرأ نص الاستعلام: استعلام واحد، من غير تعليق، ومن غير أي كلمة بتكتب أو بتقفل، وبيفحص برّه النصوص والأسماء بين علامات تنصيص. أي حاجة تانية تترفض محليًا قبل ما توصل للسيرفر: `OMNI-CON-016` لأكتر من استعلام، و`OMNI-CON-017` لمش قراءة أو لكلمة كتابة.
- **بيمنع كمان**: `SELECT ... INTO`, `FOR UPDATE`, `EXPLAIN ANALYZE`, `WITH ... (DELETE ... RETURNING)`, وأي تعليق (`--`, `/* */`, `#`)، واستعلامين في نص واحد. والكلمة جوه نص عادي (`'please delete; -- me'`) مش بتتحسب.
- **بيعدي**: `nextval()` (تسلسل)، والدوال اللي بتكتب جوه جلستها، والقراءات الطويلة. الحل الحقيقي ليهم: login بصلاحية `SELECT` بس، وحارس الجلسة على المحرك.
- **حارس الجلسة**: PostgreSQL `25006`، MySQL `1792`، Oracle `ORA-01456`. **SQL Server مالوش جلسة قراءة فقط**، فالحماية من صلاحيات الـlogin (خطأ `229`)، و`check_connection()` بترجّع تحذير باسم `db_datareader` لو السيرفر قبل كتابة، و`read_only_proof()` بتقول `enforced=False`.
- **فلتر pushdown**: أي قيمة جاية من المستخدم تروح `pushdown_filter(table, column, op, value)` — العمود بيقتس والاسم بيتحوّل بارامتر. `pushdown(table, where)` للنص الموثوق بس، وبيترفض لو فيه تعليق أو استعلام تاني أو كلمة كتابة.
- **الإثبات**: `insert`/`update`/`delete` على الأربعة، و`create`/`alter`/`drop` على PostgreSQL بس، وكل محاولة بتترجع rollback.
- كل سطر فوق متثبت باختبار في `tests/test_connectors_guard_limits.py` و`tests/test_connectors_hardening.py`.
