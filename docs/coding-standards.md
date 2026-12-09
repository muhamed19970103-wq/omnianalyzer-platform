# معايير الكود — Coding Standards

## 1. اللغة والأدوات

| البند | القرار |
|---|---|
| Python | 3.12 (الهدف)، `from __future__ import annotations` في كل ملف |
| التنسيق | `ruff format`، عرض السطر 100 |
| الفحص | `ruff check` بمجموعة صارمة (E,W,F,I,N,UP,B,C4,DTZ,T20,PT,SIM,PTH,RUF,ARG,PL,S,ANN,D,TRY,EM,LOG,G) |
| الأنواع | `mypy --strict` على كل الحزمة، لا `Any` إلا على حدود الإضافات |
| الاختبارات | `pytest` + `hypothesis`، تغطية لا تقل عن 85% |
| التوثيق | docstring بستايل Google لكل وحدة وصنف ودالة عامة |

## 2. قواعد إلزامية

1. **لا `float` في أي مسار مالي.** `Decimal` أو `int` بالوحدات الصغرى.
2. **لا `datetime` بلا منطقة زمنية.** `datetime.now(UTC)` وليس `datetime.now()`.
3. **لا `eval`/`exec`/`pickle` على بيانات مستخدم.** أبدًا.
4. **لا `except Exception: pass`.** كل استثناء يُصنَّف ويُسجَّل ويُترجم إلى رسالة مفهومة.
5. **لا حالة عالمية قابلة للتعديل.** التبعيات تُمرَّر صراحة.
6. **كل دالة عامة إما تُرجع قيمة أو ترفع استثناءً مصنّفًا** — لا `None` صامت عند الخطأ.
7. **كل ملف جديد يبدأ بـ docstring يشرح «لماذا»، لا «ماذا».**
8. **لا TODO ولا placeholder في كود يُسلَّم.** إن لم يكتمل، يُسمّى ويُعلَن كـ«لم يُنفَّذ».
9. **الرسائل العربية** تُكتب بإنجليزية تقنية للأسماء والوحدات (`money`, `dataset`, `lineage`).
10. **لا سحر أرقام**: أي رقم ذي معنى يُسمّى ثابتًا (`REVIEW_THRESHOLD`, `DOMAIN_BOUNDS`).

## 3. بنية الملف

```python
"""Why this module exists, in two or three sentences."""

from __future__ import annotations

# 1. stdlib
# 2. third-party
# 3. first-party (omni.*)

CONSTANTS: Final[int] = 42


class Thing:
    """What it represents and the invariant it protects."""


def helper(value: str) -> str:
    """One sentence: what it returns. Then edge cases and errors."""
```

## 4. الأخطاء

```python
raise OmniValueError(
    "column 'total' contains 3 values that are not money",
    code="OMNI-VAL-014",
    context={"column": "total", "bad_rows": 3, "first_row": 1204},
)
```

- الترميز `OMNI-<AREA>-<NNN>`، والمناطق: `CORE, VAL, IO, PARSE, RULE, JOB, SEC, REP`.
- كل خطأ يحمل سياقًا قابلًا للتسلسل (JSON) ليظهر في الـaudit.
- رسالة الخطأ تقول **ما حدث** و**ما يمكن فعله**، بلا لوم للمستخدم.

## 5. الاختبارات

| النوع | الإلزام |
|---|---|
| وحدة | لكل دالة عامة، بما فيها حالات الحدود |
| property-based | لكل ثابت رياضي (ترتيب، تقريب، هاش) |
| تكامل | لكل مسار كامل (مثال: 5 عمليات + replay) |
| golden | لكل مُخرَج يجب ألّا يتغير (تقرير، هاش) |
| فحص أداء | يُقاس ويُسجَّل، لا يُدّعى |

قاعدة صارمة: **لا رقم في تقرير بلا أمر شُغِّل ونتيجته**. ما لم يُشغَّل يُكتب «لم يُختبر» مع
السبب والبديل.

## 6. المراجعة (Review)

قبل أي تسليم:

- `make verify` يمرّ كاملًا (lint + types + schemas + tests).
- لا انخفاض في التغطية.
- كل رقم مذكور في التقرير له مصدر في مخرجات أمر.
- لا تعديل على ملفات مرحلة سابقة إلا بإضافة (additive only).
