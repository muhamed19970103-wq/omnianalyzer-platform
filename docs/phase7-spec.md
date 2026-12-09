# مواصفة المرحلة 7: محرك التحليل الأساسي

## 1. نص المواصفة كما وصلت

PHASE 7 - CORE ANALYSIS ENGINE

Deliver: profiling, duplicate/fuzzy-duplicate detection (Rust-accelerated), entity resolution/record linkage with explainable match scores, join/group/pivot/window at scale, time-series and forecasting, statistics and hypothesis tests, regression, clustering, explainable anomaly detection, Arabic/English text analytics, two-version file diff.

Tests: statistical correctness vs scipy/statsmodels references, linkage precision/recall on benchmark sets, 100M-row performance, anomaly detection rates on seeded data.

## 2. الأرقام الأربعة التي طُلبت قبل أول كود

| السؤال | القياس | النتيجة |
| --- | --- | --- |
| rustc/cargo موجودان؟ | `which rustc cargo` ثم محاولة تركيب حقيقية: `curl` لـ`rustup-init` من static.rust-lang.org (HTTP 200، 21,347,088 بايت) ثم `rustup-init -y --profile minimal --default-toolchain stable --no-modify-path` (exit=0) | لم يكونا موجودين، ورُكّبا: rustc 1.100.1، cargo 1.100.1 في `~/.cargo/bin` |
| أكبر عدد صفوف يُعالج فعلًا | `scripts/bench_rows.py`: بناء 50,000,000 صف في 100 جزء Parquet (177,839,880 بايت) ثم group-by وwindow وjoin على الملف كله | 50,000,000 صف: group-by 0.799 ث، window 1.773 ث، join 0.630 ث، ذروة RSS 1,261.4 ميجابايت من 1,993 ميجابايت بلا swap |
| scipy/statsmodels مركبان؟ | `importlib.metadata` ثم `uv pip install scipy statsmodels scikit-learn` | لم يكونا مركّبين، ورُكّبا: scipy 1.18.1، statsmodels 0.15.0، scikit-learn 1.9.1 |
| مجموعة linkage مرجعية | لا بيانات عملاء ولا مجموعة منشورة على الجهاز | تُولَّد مجموعة معلنة بحقيقة مزروعة، وتُضاف FEBRL/RLdata المنشورة للمقارنة (قرار محمد) |

**بند 100 مليون صف.** «لم يُختبر» في المسار الأول: 50 مليون احتاجت 1.26 جيجا، والضعف يحتاج نحو 2.5 جيجا على جهاز سقفه 1.99 جيجا بلا swap. البديل المطلوب: مسار دفعات مع spill على القرص، وقياس أكبر رقم يصل إليه، ويُكتب الرقم الذي يخرج منه.

## 3. خطة الوحدات بالترتيب

| # | الوحدة | الملف | الاختبار |
| --- | --- | --- | --- |
| 1 | تنميط الأعمدة والجداول | `src/omni/analysis/profile.py` | 11 اختبارًا: nulls، distinct، مال `Decimal`، نصوص، تواريخ، منطقي، عمود فارغ، تكرار صفوف، JSON |
| 2 | كشف التكرار والتكرار الضبابي بمحرك Rust | `src/omni/analysis/dedup.py` + `rust/omni_dedup` | مقارنة بمسافة تحرير محسوبة في بايثون على 1000 زوج، وسرعة Rust مقابل بايثون |
| 3 | ربط السجلات بدرجة قابلة للتفسير | `src/omni/analysis/linkage.py` | precision/recall على مجموعة مولّدة بحقيقة مزروعة، ثم على FEBRL/RLdata |
| 4 | join/group/pivot/window على نطاق | `src/omni/analysis/relational.py` | تطابق مع pandas على حالات معروفة، وقياس على 50 مليون |
| 5 | سلاسل زمنية وتنبؤ | `src/omni/analysis/timeseries.py` | مقارنة مع statsmodels على نفس السلسلة، وMAPE/MASE برقم |
| 6 | إحصاء واختبارات فرض | `src/omni/analysis/stats.py` | مقارنة مع scipy: t، chi-square، Mann-Whitney، ANOVA، مع p-value برقم |
| 7 | انحدار | `src/omni/analysis/regression.py` | مقارنة مع statsmodels OLS: المعاملات وR² والخطأ المعياري |
| 8 | تجميع | `src/omni/analysis/cluster.py` | مقارنة مع scikit-learn على نفس البذرة، ومقياس اتفاق التقسيم |
| 9 | كشف شذوذ قابل للتفسير | `src/omni/analysis/anomaly.py` | معدل كشف على بيانات مزروعة، وسبب مكتوب لكل شذوذ |
| 10 | تحليل نص عربي/إنجليزي | `src/omni/analysis/text.py` | تكرار كلمات، n-grams، كشف لغة، وتطبيع عربي من المرحلة 6 |
| 11 | مقارنة نسختين من ملف | `src/omni/analysis/diff.py` | صفوف مضافة/محذوفة/معدّلة بالحقل، وبصمة لكل نسخة |

## 4. قرارات محمد على المرحلة

1. جلب FEBRL/RLdata المنشورة والمقارنة بها بجانب المجموعة المولّدة.
2. تسجيل 100 مليون «لم يُختبر» بالسبب الرقمي، ثم قياس مسار الدفعات مع spill وكتابة الرقم الأكبر.
3. محاولة تركيب `maturin` فعليًا وكتابة النتيجة، ولو فشلت فبناء الإضافة بأداة بديلة مع السبب.
4. لا تسليم للمرحلة 7 قبل كلمة محمد، وكل رقم في التقرير بجانبه الأمر الذي أنتجه.
