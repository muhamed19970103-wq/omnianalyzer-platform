# المرحلة 13B — تسليم نظام التصميم والواجهة التجارية

تقرير تسليم المرحلة 13B: ما نُفّذ، وما اختُبر، وما قيس، وما بقي مفتوحًا بالاسم.

## 1. ما نُفّذ، جزءًا جزءًا

| الجزء | ما نُفّذ | الملفات | الاختبارات |
|---|---|---|---|
| 13B-1 | توكنز تصميم، ثلاث مظاهر (فاتح/غامق/تباين عالٍ)، فحص توكنز، محوّل ثيم للرسوم، خطوط IBM Plex مضمّنة | `omni/ui/tokens/`, `omni/ui/tokens.py`, `omni/ui/theme.py`, `omni/ui/viz_theme.py`, `omni/ui/fonts/` | `test_theme_contract.py`, `test_ui_design.py`, فحص `token_lint` |
| 13B-2 | مكتبة مكوّنات (أزرار، بطاقات، شارات، جداول، حالات فارغة) + QSS للمكوّنات + معرض أنماط | `omni/ui/components/` | `test_ui_components.py` |
| 13B-3 | الشل: شاشة بداية، لوحة أوامر Ctrl+K، بحث شامل، مسار تنقّل، مركز مهام، مركز تنبيهات | `omni/ui/shell/` | `test_ui_shell.py` |
| 13B-4 | شخصيات + معرض قوالب من `omni.templates` | `omni/templates/`, `omni/ui/shell/templates_gallery.py` | `test_templates.py`, `test_ui_onboarding.py` |
| 13B-5 | خدمة استيراد + شاشة استيراد (معاينة، تسمية الجدول) | `omni/imports/`, `omni/ui/shell/import_screen.py` | `test_imports*.py` |
| 13B-6 | معالج أول تشغيل، مشاريع نموذجية، جولة تعريفية، حالات فارغة تعلّمية | `omni/ui/shell/onboarding.py`, `omni/ui/shell/tour.py`, `omni/samples/` | `test_ui_onboarding.py`, `test_samples.py` |
| 13B-7 | واجهة الثقة: نوع الرقم (منقول/محسوب/اقتراح)، درجة الثقة، نافذة المصدر | `omni/trust/`, `omni/ui/shell/trust.py` | `test_trust.py`, `test_ui_trust.py` |
| 13B-8 | براندنج (اسم، علامة، لون)، كتالوج نصوص عربي/إنجليزي، مرايا أيقونات RTL | `omni/branding/`, `omni/ui/brand.py` | `test_branding.py`, `test_packaging_datas.py` |
| 13B-9 | ترخيص/تجربة محلية، حزمة دعم، إشعار تحديث من ملف، وضع عرض بعلامة، لقطات شاشة، ورقة مميزات | `omni/commercial/`, `omni/samples/demo.py`, `scripts/capture_shell.py` | `test_commercial_*.py` (23), `test_ui_demo_mode.py` (5), `test_ui_screenshots.py` (1) |

## 2. الأرقام المقاسة (لا المتوقعة)

الجهاز: نواة واحدة، ~2 جيجابايت، لينكس، DuckDB 1.5.6، PySide6 6.12.1، كل الرسم offscreen.

| القياس | الرقم |
|---|---|
| فتح Parquet مليون صف (5.8 ميجا) — view + count | 15 مللي |
| أول 100 صف من المليون | 5 مللي |
| تجميع group-by على مليون صف | 17 مللي |
| أول شاشة (تطبيق + نافذة + شل + رسم) | 134 مللي |
| صورة النافذة 1440×900 | 10 مللي |
| صفحة الجدول عند الصف 10,000,000 | 242 مللي أول مرة، 134 مللي بعدها |
| شارت 12 عمودًا | 327 مللي |
| داشبورد 4 شارتات | 1,126 مللي |
| شارت 50,000 فئة — **قبل** السقف | لم ينتهِ في 100 ثانية |
| شارت 50,000 فئة — **بعد** السقف | **381 مللي** |

## 3. جدول التغطية بعمود المرحلة

| # | البند | الملف والدالة | الاختبار | المرحلة | الحالة |
|---|---|---|---|---|---|
| 1 | جداول افتراضية لعشرة ملايين صف | `omni/ui/grid.py`: `DuckTableModel` | `test_ui_grid.py` | 13 | ✅ |
| 2 | متصفح مشروع وكتالوج | `omni/ui/window.py`: `_build_catalog` | `test_ui_window.py` | 13 | ✅ |
| 3 | باني مسارات بتتبّع بصري | `omni/ui/pipeline.py` | `test_ui_pipeline.py` | 13 | ✅ |
| 4 | إضافة خطوة مسار من الواجهة | `PipelinePanel.add_step` | `test_ui_design.py` | 13 | ✅ |
| 5 | عارض مصدر يميّز الخلية | `omni/ui/inspector.py` | `test_ui_inspector.py` | 13 | ✅ |
| 6 | طابور مراجعة القيم قليلة الثقة | `omni/ui/review.py` | `test_ui_design.py` | 13 | ✅ |
| 7 | واجهة عربي RTL كاملة | `omni/ui/window.py`, `grid.py` | `test_ui_window.py` | 13 | ✅ |
| 8 | مظاهر وتباين | `omni/ui/theme.py` | `test_ui_access.py` | 13 | ✅ |
| 9 | سيناريوهات لوحة المفاتيح | `omni/ui/window.py`: `_build_actions` | `test_ui_keyboard.py` | 13 | ✅ |
| 10 | مهام خلفية قابلة للإلغاء | `omni/ui/jobs.py` | `test_ui_jobs.py` | 13 | ✅ |
| 11 | مصمم داشبورد بالسحب والإفلات | `omni/ui/designer.py` | `test_ui_designer.py` | 13 | ✅ |
| 12 | محرر رسم بمعاينة حية | `ChartEditor` | `test_ui_designer.py` | 13 | ✅ |
| 13 | لوحات فلاتر وبارامترات | `FilterPanel` | `test_ui_design.py` | 13 | ✅ |
| 14 | معرض رسوم (16 شكلًا) | `ChartGallery` | `test_ui_designer.py` | 13 | ✅ |
| 15 | مفتش يربط الرسم بصفوف المصدر | `SourceInspector` | `test_ui_inspector.py` | 13 | ✅ |
| 16 | اختبارات أتمتة واجهة | `tests/test_ui_automation.py` | 5 مسارات | 13 | ✅ |
| 17 | بنشمارك استجابة | `test_ui_benchmark.py` | 10 مليون صف: 34 مللي أول صفحة | 13 | ✅ |
| 18 | لقطات RTL | `scripts/ui_screens.py` | 19 صورة في `/downloads` | 13 | ✅ |
| 19 | اختبارات إتاحة | `test_ui_access.py` | تسميات، تباين | 13 | ✅ |
| 20 | حفظ وتحميل التصميم بنسخة | `designer.py`: `save_design` | `test_ui_design.py` | 13 | ✅ |
| 21 | توكنز وثلاث مظاهر وخطوط | `omni/ui/tokens/`, `fonts.py` | `test_theme_contract.py` | 13B-1 | ✅ |
| 22 | مكتبة مكوّنات ومعرض | `omni/ui/components/` | `test_ui_components.py` | 13B-2 | ✅ |
| 23 | الشل (هوم، Ctrl+K، بحث، مهام، تنبيهات) | `omni/ui/shell/` | `test_ui_shell.py` | 13B-3 | ✅ |
| 24 | شخصيات وقوالب | `omni/templates/` | `test_templates.py` | 13B-4 | ✅ |
| 25 | استيراد وشاشة استيراد | `omni/imports/` | `test_imports.py` | 13B-5 | ✅ |
| 26 | معالج أول تشغيل وجولة | `onboarding.py`, `tour.py` | `test_ui_onboarding.py` | 13B-6 | ✅ |
| 27 | واجهة الثقة | `omni/trust/`, `shell/trust.py` | `test_ui_trust.py` | 13B-7 | ✅ |
| 28 | براندنج وعربي/إنجليزي | `omni/branding/` | `test_branding.py` | 13B-8 | ✅ |
| 29 | ترخيص وتجربة محلي | `omni/commercial/licence.py` | `test_commercial_licence.py` | 13B-9 | ✅ |
| 30 | حزمة دعم بلا بيانات عمل | `omni/commercial/support.py` | `test_commercial_support.py` | 13B-9 | ✅ |
| 31 | إشعار تحديث من ملف | `omni/commercial/updates.py` | `test_commercial_updates.py` | 13B-9 | ✅ |
| 32 | وضع عرض بعلامة ظاهرة | `omni/commercial/demo.py` | `test_ui_demo_mode.py` | 13B-9 | ✅ |
| 33 | لقطات شل بثلاث مظاهر | `scripts/capture_shell.py` | `test_ui_screenshots.py` | 13B-9 | ✅ |
| 34 | سقف فئات مع إعلان الرقم الحقيقي | `omni/viz/categories.py` | `test_viz_categories.py` | 13B-9 | ✅ |
| 35 | ورقة مميزات تقول الناقص | `docs/feature-sheet.md` | — | 13B-9 | ✅ |

## 4. المفتوح بالاسم (لم يُختبر أو لم يُنفّذ)

1. **المثبت (NSIS) لم يمرّ أخضر ولا مرة.** آخر تشغيل حقيقي: التثبيت الصامت نجح (`installed exe bytes: 23955691`) وقائمة ابدأ ظهرت، وفشل الفحص على سطح المكتب لأن NSIS يكتب على الـPublic Desktop والفحص كان يقرأ سطح مكتب المستخدم. الإصلاح مكتوب وغير مُثبت.
2. **بناء ويندوز متوقف** لأن GitHub Actions رفض تشغيل المهام: «The job was not started because recent account payments have failed or your spending limit needs to be increased».
3. **توقيع الكود: غير موقّع — بقرار المستخدم.**
4. **لم يُختبر على ويندوز 10/11 نضيف**؛ الاختبار على runner ويندوز 2022/2025، ومنصة Wine كدليل إضافي عند توفرها.
5. **Soak: أقصى 6 ساعات** على الـrunner، لا 24.
6. **عمود بفئات شبه فريدة** (رقم مستند/اسم عميل فريد): الرسم يتجمّع لـ30 + «الباقي» ولا يقول للمستخدم إن نوع الرسم غير مناسب للعمود.
7. **دين mypy**: ستة ملفات مسلّمة مستثناة من البوابة الصارمة.
8. **بديل Job Object** لعزل العمليات على ويندوز غير منفّذ (المستخدم: `taskkill /T /F`).
9. **مسار `.msg`** غير مختبر (يحتاج ملفًا حقيقيًا)، و**OCR (paddleocr)** غير مضمّن في النسخة.

## 5. حالة سلسلة بناء ويندوز (بالدليل، بتاريخ 2026-12-08)

- **آخر بناء حقيقي اشتغل:** run `48072830252` على `fccc7bd` — `diagnose` و`build` و`smoke` نجحوا، و`installer` فشل بسبب فحص خاطئ من عندنا (كان يقرأ سطح مكتب المستخدم، وNSIS يكتب على `C:\Users\Public\Desktop`). الإصلاح في `f72af65`، **ولم يُثبت**.
- **بعد كده كل التشغيلات لم تبدأ أصلًا.** كل الـjobs رجعت بفشل في ثوانٍ و**صفر steps**، والـannotation بالنص:
  «The job was not started because recent account payments have failed or your spending limit needs to be increased».
- **تجارب تسمية السبب:** (1) ريبو جديد private تحت نفس الحساب `omnianalyzer-build` → نفس الحجب على ubuntu وwindows. (2) صور runner مثبتة (`ubuntu-22.04`, `windows-2022`) → نفس الحجب. (3) فرع `omnianalyzer-build` داخل ريبو آخر private (`proeditor`) بـ`workflow_dispatch` فقط → نفس الحجب، والفرع أُزيل بعد التجربة.
- **مقارنة:** ريبو `proeditor` نفسه كانت جوباته اتاخدت على runners قبل سريان الحجب (runner `GitHub Actions 1000000389`، 20 خطوة) — فالحجب ليس على الحساب من أوله، لكنه يسري على كل تشغيل جديد الآن.
- **المسار البديل المعتمد:** بناء على منصة Wine (بايثون ويندوز + PyInstaller + `makensis`). حزمة السورس الجاهزة: `omnianalyzer-src.zip` — 1,160,682 بايت، sha256 `91b18174…c1a77`، 252 ملفًا.

## 6. العيب الذي كان سيمنع أي نسخة مسلَّمة من أن تفتح نافذة

**العَرَض (من بناء Wine عند محمد):** `--version` و`--check` بيطبعوا السطر الصح، وسجل الإقلاع
بيكتب `OMNI-STARTUP-OK` وعنوان النافذة، والعملية شغالة ومستجيبة — **والنافذة مش بتظهر**.

**السبب:** `src/omni/ui/app.py` كان فيه `os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")`
جوه `create_app()`، و`create_app()` بتتنادى في كل إقلاع. على جهاز المستخدم المتغير مش موجود،
فالبرنامج كان بيختار منصة `offscreen` بنفسه: يرسم الشجرة كلها في الذاكرة، يرد على «هل مستجيب»
بـTrue، يطبع عنوان النافذة، ولا يرسم بكسل واحد على شاشة. أي نسخة تتسلّم كانت هتفتح من غير
نافذة على ويندوز محمد بالظبط، والسجل يقول «تمام».

**الدليل المقاس** (المتغير محذوف من البيئة، ثم `create_app([])`):

```
before: None
after : offscreen
platformName: offscreen
```

**ليه الفحص في CI ما رصدوش:** الـworkflow بيصدّر `QT_QPA_PLATFORM=offscreen` بنفسه في كل خطوة
(`build-windows.yml` سطور 68، 104، 146، 196). فالفحص كان بيشتغل على نفس الحلقة اللي
بيشتغل عليها البناء، لا على الحلقة اللي بيشوفها المستخدم. **الدرس:** فحص بيئات العرض لازم
يشتغل في بيئة زي بيئة المستخدم بالظبط، وإلا بيختبر نفسه.

**الإصلاح:** السطر اتشال (`create_app` بقت لا تختار منصة أبدًا، وتوثيقها بيقول كده)، والاختبارات
والسكربتات بتحط `offscreen` بنفسها (18 ملف `test_ui_*` + `test_desktop.py` + `scripts/ui_screens.py`
+ `scripts/capture_shell.py` + `scripts/screens_all.py`)، فمفيش حاجة كانت معتمدة على السطر.

**حارس الانحدار:** `tests/test_startup_platform.py` بيشغّل `create_app` في عملية مستقلة ببيئة
منزوع منها `QT_QPA_PLATFORM` وبـ`QApplication` بديل (فما بيحتاجش شاشة)، وبيتأكد إن المتغير
فضل `None`. **فشل قبل الإصلاح** بالرسالة `assert 'QT_QPA_PLATFORM=None' in "QT_QPA_PLATFORM='offscreen'"`،
**وعدّى بعده**.

**اللي لسه مش معروف:** إن كان Qt 6.12 بيرسم نوافذ على Wine أصلًا. محمد جرّب
`QT_QPA_PLATFORM=windows` والنافذة ما ظهرتش برضه، وProEditor (Qt 6.8.3) ظهر عنده. يعني
احتمال يكون قيد في Wine/Qt 6.12 لا في كودنا. الدليل البصري بقى بيتاخد من `grab()` مش من
مدير نوافذ: `scripts/screens_all.py` بيطلّع صورة لكل تاب.
