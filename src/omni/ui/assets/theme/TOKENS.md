# OmniAnalyzer — Design Tokens · اتجاه B (جدول كثيف)

مولّد آليًا من `tokens.json` (مصدر الحقيقة الوحيد) — لا تعدّل هذا الملف يدويًا.

الخط: **Cairo** مضمّن محليًا · الاتجاه: **RTL** · شبكة المسافات: **4px** · النسخة 1.0.0


## 1) الألوان — الفاتح والداكن

علامة `=` معناها إن اللون ما بيتغيرش بين الوضعين.


### الأسطح (surfaces)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `bg_app` | `#EDF0F4` | `#0B1018` |  |
| `bg_canvas` | `#F7F9FB` | `#101823` |  |
| `bg_surface` | `#FFFFFF` | `#141C28` |  |
| `bg_row_alt` | `#FAFBFD` | `#121A25` |  |
| `bg_selected` | `#E7F0F9` | `#1B2A3B` |  |
| `bg_titlebar` | `#07192B` | `#060C14` |  |
| `bg_sidebar` | `#0F2C49` | `#0F2C49` | = |
| `bg_sidebar_deep` | `#0A2038` | `#0A2038` | = |
| `bg_table_header` | `#E9EEF4` | `#1A2432` |  |
| `bg_table_header_hover` | `#E1E8F1` | `#202C3B` |  |
| `bg_table_header_pressed` | `#DCE4EE` | `#22303F` |  |
| `bg_pinned` | `#EDF1F6` | `#1A2432` |  |
| `bg_total_row` | `#E3EBF3` | `#1E2A39` |  |

### الحدود (borders)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `border_default` | `#C7D1DC` | `#24303F` |  |
| `border_subtle` | `#DFE6EE` | `#1C2734` |  |
| `border_grid` | `#D3DCE6` | `#22303F` |  |
| `border_row` | `#EDF1F5` | `#1B2430` |  |
| `border_strong` | `#BCC8D6` | `#2E3C4C` |  |
| `border_sidebar` | `#1B3D5C` | `#1B3D5C` | = |
| `focus_ring` | `#1D6FA5` | `#2E8FC4` |  |

### النص (text)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `text_primary` | `#16202C` | `#E6EDF6` |  |
| `text_secondary` | `#4E5F73` | `#A7B6C7` |  |
| `text_faint` | `#64748B` | `#8A9AAC` |  |
| `text_header` | `#3C4E63` | `#B9C8D8` |  |
| `text_onDark` | `#D5E2F0` | `#D5E2F0` | = |
| `text_onDark_muted` | `#8FA6BC` | `#8FA6BC` | = |
| `text_onDark_faint` | `#7E96AE` | `#7E96AE` | = |

### الشريط الجانبي (nav)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `nav_item` | `#C3D3E4` | `#C3D3E4` | = |
| `nav_hover` | `#1A3C5B` | `#1A3C5B` | = |
| `nav_selected` | `#1D6FA5` | `#1D6FA5` | = |

### لون التمييز (accent)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `accent_primary` | `#1D6FA5` | `#2E8FC4` |  |
| `accent_hover` | `#1A5F8F` | `#3AA0D6` |  |
| `accent_pressed` | `#164E75` | `#1F6E9B` |  |
| `accent_pressed_bg` | `#D3E3F1` | `#16324A` |  |
| `accent_soft` | `#E7F0F9` | `#16324A` |  |
| `accent_text` | `#0F4E77` | `#8FCBEF` |  |

### حالات (status)

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `success` | `#1B7A4B` | `#4ADE80` |  |
| `success_bg` | `#E4F1E9` | `#12301F` |  |
| `success_border` | `#93C4A8` | `#2C6B45` |  |
| `warning` | `#8A5A0D` | `#F5A524` |  |
| `warning_bg` | `#FAEEDA` | `#33240C` |  |
| `warning_border` | `#E3C48B` | `#6B4A16` |  |
| `danger` | `#AC2B25` | `#F26D6D` |  |
| `danger_bg` | `#FBE6E4` | `#35171A` |  |
| `danger_border` | `#E7B3AF` | `#7A3238` |  |
| `info` | `#1B5C88` | `#8AA4FF` |  |
| `info_bg` | `#E7F0F9` | `#1A2140` |  |
| `info_border` | `#A9C8DE` | `#3B4785` |  |

### رسوم وتمرير

| المفتاح | الفاتح | الداكن | |
|---|---|---|---|
| `chart_1` | `#1D6FA5` | `#4FA3D1` |  |
| `chart_2` | `#1B7A4B` | `#4ADE80` |  |
| `chart_3` | `#C08A16` | `#F5A524` |  |
| `chart_4` | `#AC2B25` | `#F26D6D` |  |
| `chart_5` | `#5B6ABF` | `#8AA4FF` |  |
| `scroll_handle` | `#C3CDDA` | `#2A3746` |  |
| `scroll_handle_hover` | `#A9B7C7` | `#3A4A5C` |  |

## 2) الفرق بين الوضعين — ألوان فقط

إجمالي مفاتيح اللون: **56** · اتغيّر: **47** · ثابت: **9**.

الثابت هو عائلة الشريط الجانبي الكحلي (هوية بصرية مقصودة تفضل في الوضعين): `bg_sidebar`، `bg_sidebar_deep`، `border_sidebar`، `nav_hover`، `nav_item`، `nav_selected`، `text_onDark`، `text_onDark_faint`، `text_onDark_muted`.


كل حاجة تانية (أسطح المحتوى، الحدود، النص، التمييز، الحالات) بتتبدّل قيمها بس — المقاسات والخطوط والمسافات وأنصاف الأقطار ومقاسات الجدول **مشتركة ومش بتتغير**.


الفروق الجوهرية اللي المفروض تتنفيذ:

- **الأسطح:** الفاتح أبيض `#FFFFFF` على خلفية `#EDF0F4`؛ الداكن `#141C28` على `#0B1018` (عمق أقل في التباين بين السطح والخلفية).

- **الحدود:** الفاتح رمادي فاتح `#C7D1DC`؛ الداكن `#24303F` (حدود أوضح نسبيًا لأن السطح داكن).

- **النص:** الفاتح `#16202C` (تباين 16.4:1)؛ الداكن `#E6EDF6` (14.5:1).

- **التمييز:** الفاتح `#1D6FA5`؛ الداكن `#2E8FC4` (أفتح شوية عشان يبان على خلفية داكنة).

- **الحالات:** نفس الدلالة، لكن في الداكن النص بيبقى فاتح والخلفية غامقة (`success #4ADE80` على `#12301F` مثلًا).


## 3) الخطوط

| الدور | القيمة |
|---|---|
| العائلة | `Cairo` + `Tajawal`, `Noto Sans Arabic`, `Segoe UI` |
| التضمين | `assets/fonts/Cairo-{Regular,SemiBold,Bold}.ttf` — محلي بدون CDN |
| الأحجام (px) | xs=9 · sm=9.5 · caption=10 · label=10.5 · base=11.5 · md=12.5 · kpi=16 · title=21 · display=26 |
| الأوزان | regular=400 · semibold=600 · bold=700 |
| ارتفاع السطر | tight=1.15 · normal=1.35 · loose=1.5 |
| الأرقام | Tabular (tnum+lnum) ومحاذاة LTR inside RTL cell |

## 4) المسافات — شبكة 4px

| المفتاح | px |
|---|---|
| `space.0` | 0 |
| `space.px` | 1 |
| `space.0_5` | 2 |
| `space.1` | 4 |
| `space.1_5` | 6 |
| `space.2` | 8 |
| `space.2_5` | 10 |
| `space.3` | 12 |
| `space.3_5` | 14 |
| `space.4` | 16 |
| `space.5` | 20 |
| `space.6` | 24 |
| `space.8` | 32 |

## 5) أنصاف الأقطار

| المفتاح | px | الاستخدام |
|---|---|---|
| `radius.xs` | 3 | الشارات (badges) |
| `radius.sm` | 4 | الحقول والأزرار الصغيرة |
| `radius.md` | 5 | الأزرار والقوائم |
| `radius.lg` | 6 | البطاقات |
| `radius.xl` | 9 | الـtoast والأيقونات الكبيرة |
| `radius.pill` | 999 | العدّادات |

## 6) الظلال

- `shadow.none`: `none`
- `shadow.card`: `0 1px 2px rgba(16,35,66,0.05)`
- `shadow.popover`: `0 10px 26px rgba(15,44,73,0.22)`
- `shadow.toast`: `0 10px 26px rgba(15,44,73,0.22)`

> QSS لا يدعم box-shadow — استخدم QGraphicsDropShadowEffect(blur=26, dx=0, dy=10, color=rgba(15,44,73,56))


## 7) المقاسات (metrics)

| العنصر | القيمة |
|---|---|
| اتجاه الواجهة | `rtl` |
| نافذة | أدنى 1180×720 · افتراضي 1440×900 |
| الشريط الجانبي | 208px (مطوي 56px) |
| شريط العنوان | 30px |
| الـRibbon | تبويبات 25px + جسم 58px |
| شريط المشروع | 40px |
| شريط الخطوات | 30px |
| شريط KPI | 48px |
| رأس/تذييل البطاقة | 32px / 22px |
| شريط الحالة | 24px |
| **الجدول** | رأس 27px · صف الفلتر 24px · الصف 26px · صف الإجمالي 26px · حشو الخلية 7px · خط الشبكة 1px |
| **الأعمدة** | ترقيم 34 · كود الحساب 74 · اسم الحساب auto (min 200) · قيم 104 · وسط 66 · نسبة 56 · المصدر 112 · الحالة 56 |
| الأيقونات | sm 15 · md 19 · lg 26 |
| الـToast | عرض 288px · نصف قطر 6 · شريط جانبي 3px |

## 8) فحص التباين (WCAG 2.1 AA = 4.5:1 للنص العادي)

| الوضع | النص | على | النسبة | النتيجة |
|---|---|---|---|---|
| فاتح | `text_primary` | `bg_surface` | 16.44:1 | PASS |
| فاتح | `text_secondary` | `bg_surface` | 6.55:1 | PASS |
| فاتح | `text_faint` | `bg_surface` | 4.76:1 | PASS |
| فاتح | `text_header` | `bg_table_header` | 7.31:1 | PASS |
| فاتح | `text_primary` | `bg_row_alt` | 15.88:1 | PASS |
| فاتح | `text_primary` | `bg_selected` | 14.27:1 | PASS |
| فاتح | `text_primary` | `bg_total_row` | 13.66:1 | PASS |
| فاتح | `accent_text` | `accent_soft` | 7.67:1 | PASS |
| فاتح | `success` | `success_bg` | 4.59:1 | PASS |
| فاتح | `warning` | `warning_bg` | 5.16:1 | PASS |
| فاتح | `danger` | `danger_bg` | 5.61:1 | PASS |
| فاتح | `info` | `info_bg` | 6.22:1 | PASS |
| فاتح | `text_onDark` | `bg_sidebar` | 10.81:1 | PASS |
| فاتح | `text_onDark_muted` | `bg_sidebar` | 5.65:1 | PASS |
| فاتح | `nav_item` | `bg_sidebar` | 9.32:1 | PASS |
| فاتح | `bg_surface` | `accent_primary` | 5.43:1 | PASS |
| فاتح | `text_secondary` | `bg_canvas` | 6.2:1 | PASS |
| داكن | `text_primary` | `bg_surface` | 14.52:1 | PASS |
| داكن | `text_secondary` | `bg_surface` | 8.28:1 | PASS |
| داكن | `text_faint` | `bg_surface` | 5.95:1 | PASS |
| داكن | `text_header` | `bg_table_header` | 9.18:1 | PASS |
| داكن | `text_primary` | `bg_row_alt` | 14.84:1 | PASS |
| داكن | `text_primary` | `bg_selected` | 12.36:1 | PASS |
| داكن | `text_primary` | `bg_total_row` | 12.32:1 | PASS |
| داكن | `accent_text` | `accent_soft` | 7.52:1 | PASS |
| داكن | `success` | `success_bg` | 8.21:1 | PASS |
| داكن | `warning` | `warning_bg` | 7.36:1 | PASS |
| داكن | `danger` | `danger_bg` | 5.57:1 | PASS |
| داكن | `info` | `info_bg` | 6.62:1 | PASS |
| داكن | `text_onDark` | `bg_sidebar` | 10.81:1 | PASS |
| داكن | `text_onDark_muted` | `bg_sidebar` | 5.65:1 | PASS |
| داكن | `nav_item` | `bg_sidebar` | 9.32:1 | PASS |
| داكن | `bg_surface` | `accent_primary` | 4.76:1 | PASS |
| داكن | `text_secondary` | `bg_canvas` | 8.63:1 | PASS |

**النتيجة: كل الأزواج ناجحة** — الفحص آلي ومولّد مع الملف، فيقدر أي حد يعيده بعد أي تعديل لون.


## 9) ملاحظات تنفيذ مهمة

1. **التبديل بين الوضعين** = استبدال كائن `color.light` بـ `color.dark` وإعادة توليد الـQSS. مفيش أي مفتاح تاني بيتغير.

2. **QSS ما بيدعمش** `box-shadow` ولا `transition` ولا متغيرات CSS — الظلال بـ `QGraphicsDropShadowEffect`، والحركات بـ `QPropertyAnimation`.

3. **الـpseudo-states**: Qt ما بيدعمش `:first`/`:last` ولا `:not()` — أي تنسيق طرفي يتم في الكود (`setProperty` + `style().polish()`).

4. **الأرقام**: خلّي الخلايا الرقمية بمحاذاة LTR داخل شبكة RTL، والخط Cairo بأرقام Tabular عشان الأعمدة تتراص.

5. **الأعمدة المثبتة**: Qt مافيهاش تثبيت أعمدة جاهز — الطريقة: `QTableView` تاني للأعمدة المثبتة مربوط بنفس الـmodel ونفس `verticalScrollBar`، مع تظليل `bg_pinned`.

6. **الجدول الافتراضي**: استخدم `QAbstractTableModel` + `fetchMore` بدل `QStandardItemModel`، و`setUniformRowHeights` مكافئ = `verticalHeader().setDefaultSectionSize(26)` و`setSectionResizeMode(Fixed)`.

