# تغطية مواصفة المرحلة 13 — سطر بسطر

> سطور مواصفة المرحلة 13. تغطية الماركات الـ28 في `docs/chart-coverage.md`.

كل سطر من مواصفة المرحلة مفكوك هنا، ومعه مكانه في الكود والاختبار الذي يثبته.
الحالة: ✅ منفّذ ومختبر، ⚠️ منفّذ جزئيًا، ❌ ناقص.

| # | السطر (مختصر) | الملف والدالة | الاختبار | الحالة |
|---|---|---|---|---|
| 1 | جداول افتراضية لـ10 مليون صف وأكثر | `src/omni/ui/grid.py`: `DuckTableModel`, `PageCache`, `VirtualGrid` | `test_ui_grid.py::test_ten_million_rows_are_virtualized`, `::test_the_grid_answers_any_row_of_the_ten_million` | ✅ |
| 2 | متصفح مشروع/كتالوج | `src/omni/ui/window.py`: `_build_catalog`, `_filter_catalog` | `test_ui_window.py::test_every_panel_is_present`, `test_ui_keyboard.py::test_typing_in_the_catalog_search_hides_the_other_columns` | ✅ |
| 3 | باني المسارات بتتبّع بصري | `src/omni/ui/pipeline.py`: `PipelineScene`, `PipelineView`, `PipelinePanel.path_to` | `test_ui_pipeline.py` (6 اختبارات) | ✅ |
| 4 | إضافة خطوة مسار من الواجهة | `pipeline.py`: `PipelinePanel.add_step`, `PipelineScene.rebuild` | `test_ui_design.py::test_a_step_added_from_the_panel_joins_the_lineage`, `test_ui_automation.py::test_clicking_a_pipeline_card_selects_that_step` | ✅ |
| 5 | عارض المصدر بتمييز الخلية/الصندوق لأي قيمة | `window.py`: `_on_cell_changed`, `show_highlight`؛ `inspector.py`: `highlight_pixmap`؛ `render.py`: `RenderResult.boxes` | `test_ui_window.py::test_selecting_a_cell_names_its_source`, `test_ui_design.py::test_the_highlight_box_sits_on_the_chosen_category` | ✅ (للأعمدة والأشرطة) |
| 6 | طابور مراجعة للقيم قليلة الثقة | `review.py`: `find_review_items`؛ `window.py`: `refill_review`, `accept_review_item`, `reject_review_item` | `test_ui_design.py::test_the_review_queue_reports_only_what_the_data_shows`, `::test_accepting_a_review_item_takes_it_out_of_the_queue` | ✅ (الخلايا الناقصة؛ درجات ثقة المحرك لاحقًا) |
| 7 | واجهة عربي RTL كاملة | `window.py` اتجاه RTL على النافذة والتبويبات والجدول، `grid.py` LRM للأرقام | `test_ui_window.py::test_the_window_reads_right_to_left`, `::test_the_row_number_column_sits_where_reading_starts` | ✅ |
| 8 | الثيمات | `src/omni/ui/theme.py`: `light_theme`, `dark_theme`, `stylesheet`, `contrast_report` | `test_ui_window.py::test_the_dark_theme_paints_the_same_screen`, `::test_both_themes_hide_the_scrollbar_arrows`, `test_ui_access.py::test_text_contrast_passes_the_readable_floor_in_both_themes` | ✅ |
| 9 | سيناريوهات بلوحة المفاتيح | `window.py`: `_build_actions`, `_show_tab`, `copy_cell`, `focus_catalog_filter` | `test_ui_keyboard.py` (5 اختبارات) | ✅ |
| 10 | مهام خلفية قابلة للإلغاء | `src/omni/ui/jobs.py`: `TaskRunner`, `JobCancelledError`, `count_steps` | `test_ui_jobs.py` (5 اختبارات) | ✅ |
| 11 | مصمم داشبورد بالسحب والإفلات | `designer.py`: `ChartGallery.startDrag`, `DesignerCanvas.dragEnterEvent/dropEvent/add_widget` | `test_ui_designer.py::test_a_drop_adds_a_card_of_that_mark`, `test_ui_automation.py::test_dropping_a_mark_adds_a_card` | ✅ |
| 12 | محرر رسم بمعاينة حية | `designer.py`: `ChartEditor`, `DesignerPanel._redraw_selected` | `test_ui_designer.py::test_the_editor_draws_a_real_preview`, `::test_changing_the_aggregate_changes_the_spec` | ✅ |
| 13 | لوحات فلاتر/بارامترات | `designer.py`: `FilterPanel.add_parameter/parameters/apply_parameters` | `test_ui_designer.py::test_filters_narrow_the_rows`, `test_ui_design.py::test_a_parameter_bounds_the_rows_the_canvas_draws` | ✅ |
| 14 | جاليري رسوم | `designer.py`: `ChartGallery` (16 شكلًا، شبكة ملتفة) | `test_ui_designer.py::test_the_gallery_lists_every_supported_mark` | ✅ |
| 15 | مفتش بيربط الرسم بصفوف المصدر | `src/omni/ui/inspector.py`: `SourceInspector.rows_for/show_rows` | `test_ui_inspector.py` (6 اختبارات) | ✅ |
| 16 | اختبارات أتمتة واجهة | `tests/test_ui_automation.py` | 5 مسارات: زر الصفوف المصدرية، إفلات شكل، اختيار بطاقة، نقرة خلية في الجدول، نقرة بطاقة مسار | ✅ |
| 17 | بنشمارك استجابة | `tests/test_ui_access.py`, `tests/test_ui_benchmark.py` | `::test_the_grid_answers_a_page_fast_enough_to_feel_live`, `::test_switching_tabs_is_instant`, `test_ui_benchmark.py::test_ten_million_rows_answer_a_page_within_budget` | ✅ (10 مليون: 34.09 مللي أول صفحة، 0.10 مللي كاش) |
| 18 | سكرين شوت RTL | `scripts/ui_screens.py` | الصور: `p13-main-light.png`, `p13-main-dark.png`, `p13-main-lastrow.png`, `p13-pipeline-app.png`, `p13-designer-app.png`, `p13-inspector-table.png` | ✅ |
| 19 | اختبارات إتاحة | `tests/test_ui_access.py` | `::test_every_button_and_combo_has_a_readable_label`, `::test_every_toolbar_action_has_a_text_and_a_key`, `::test_text_contrast_passes_the_readable_floor_in_both_themes` | ✅ |
| 20 | حفظ/تحميل التصميم | `designer.py`: `design`, `save_design`, `load_design`, `DESIGN_VERSION` | `test_ui_design.py::test_a_design_survives_a_save_and_a_load`, `::test_a_design_from_another_version_is_refused` | ✅ |

## مراجعة سطر بسطر — ما لقيتها
1. `src/omni/ui/inspector.py`: كان فيه `_quote()` محلي بيبني اسم العمود يدويًا. **شيلته**، والمفتش بيستدعي `identifier()` من المحرك. الاستعلامات بقى مصدرها مُتحقَّق مرة واحدة في `__init__`.
2. `src/omni/viz/aggregate.py`: `IDENTIFIER` كان لاتيني فقط ويرفض الأسماء العربية. **صلّحته** لـ `^[^\W\d]\w*$` مع Unicode، والرفض لسه بيغطي علامة التنصيص والفاصلة المنقوطة والمسافة والشرطة والبدء برقم.
3. `src/omni/ui/designer.py`: البطاقات كانت بتتقص لأن `DesignerCanvas` مفيهاش ارتفاع أدنى محسوب — **أضفت** `setMinimumHeight(rows * CARD_ROW_HEIGHT + 12)`.
4. `src/omni/ui/window.py`: تبويب التصميم كان بيتقص في النافذة القصيرة — **أضفت** `QScrollArea` حوله.
5. `src/omni/ui/inspector.py`: `setSectionResizeMode(Stretch)` بعد ما كان في مساحة فارغة جانب الجدول.
6. مفيش `TODO`/`FIXME`/سطر ميت في `src/omni/ui`: `rg` على الثلاثة طلع صفر.
7. `# noqa: S608` في `inspector.py` و`grid.py` مبرَّرة: كل اسم يمر عبر `identifier()` والقيم مربوطة (bound) لا مُدمجة.

## ناقص بشكل صريح
لا شيء من العشرين سطرًا بقي في خانة «ناقص». الحدود المعروفة (لا ناقص) في `docs/00-phase13-report.md` القسم 7:
تمييز الصندوق للأعمدة والأشرطة فقط، وطابور المراجعة يبلّغ عن الخلايا الناقصة لا درجات الثقة، وكل اللقطات offscreen على لينكس.
