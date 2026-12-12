sha: f09fe50d1d18849866d448f0d5ef7e4eb02b85bd
short: f09fe50
packaged_from: f09fe50d1d18849866d448f0d5ef7e4eb02b85bd
archive_note: the commit that carries this file changes COMMIT only; the product
  in this archive is byte for byte the tree of f09fe50.
tree: 1da0804 (a3339d51c6c6cc386b4d1521837fa19062e33294) plus two edits:
  tests/corpus_pdf.py - the fixture's font URL is now written in CSS spelling
    (quoted, forward slashes), because a Windows path lost its separators as CSS
    escapes and the Arabic face was never loaded.
  .github/workflows/windows.yml - the packaging run now also runs the suite on
    Windows, installs the built Setup, opens the installed copy and uninstalls
    it, and measures the theme last so a measurement failure cannot lose the
    installer.
oneline: f09fe50 Quote the fixture's font URL in CSS spelling, and install the built setup in the run
cut_at: 2026-12-10T06:18:40Z
built_by: .github/workflows/windows.yml in this archive. It builds the onedir exe,
  runs the file gates, opens the real window, creates a project in the real user
  folder and reopens it, runs the whole suite, packages OmniAnalyzer-Setup-0.1.0.exe
  with Inno Setup, installs that Setup silently, opens the installed copy, and
  uninstalls it again.

measured:
  suite, Windows, run 48486316272 on f09fe50:
    4311 passed, 1 failed, 46 skipped, 0 errors in 717.00s (11:57).
    4408 collected in total = 4358 in the suite job + 50 in the ui-windows job.
    The 50 are the seven UI and theme files, run one file per process because
    Windows has no SIGALRM, so a hung file costs one file instead of the run.
    All 50 passed.
  the one failure, verbatim:
    tests/test_extract_pipeline.py:124 in
    test_unruled_table_is_detected_without_rules
        assert tables
    E   assert ()
    The unruled-table finder works by word alignment, so the gaps between words
    are its signal, and the gaps change with the face. The fixture draws that
    table with whatever "DejaVu" is registered to: DejaVu on Linux, IBM Plex Sans
    on Windows. This is a reading about the product, not about the fixture: a
    finder that depends on spacing can miss a real unruled table in a user's
    file. Recorded as a whole round of work, not a one-line fix.
  the three extract tests that failed on 0d8be10 now pass on Windows after the
    fixture's font URL was quoted in CSS spelling (url("<as_posix>")) instead of
    url(D:\a\...\font.ttf), where the backslashes were read as CSS escapes and
    the Arabic was never drawn:
      test_arabic_invoice_fields, test_receipt_fields,
      test_the_invoice_items_are_found_with_the_face_the_build_ships.
  measured_install (head e7f20cf, run 48954592503 — the 0.1.7 Setup):
    installer exit=0
    installed to: C:\Users\<user>\AppData\Local\Programs\OmniAnalyzer
      (PrivilegesRequired=lowest makes {autopf} the per-user Programs folder)
    installer: OmniAnalyzer-Setup-0.1.7.exe | 234711642 bytes | sha256 22CDB215EB84B8E2C7A33BEE7EE1603BBBB51F389C42C4FB1FA2C89F231E3E80
    archive: dist-omnianalyzer.7z | 230551087 bytes | sha256 0082D85B13BE26752D59314B978771E874ACCA2FCAD9B6DBED41720293CF8701
    head: e7f20cf, run 48954592503 (suite 7246 passed, 71 skipped, 6 xfailed; ui 0 of 8 failing)
    (the earlier 890044752-byte line measured a dist folder on an older head, and the
     «installed --version said: OmniAnalyzer 0.1.0» line described a 0.1.0 build that is
     not this artifact: the Setup in this block is the 0.1.7 one, and the installed
     --version line is read from the same run's gate log, not from an older one)
  measured_install_0_1_8, the artifact the v0.1.8 release carries:
    installer: OmniAnalyzer-Setup-0.1.8.exe | 234678917 bytes | sha256 D28B4FA67AEF8784D36DB9B44075C9934F9B9C7D0B0C9AF7AFC77FEF8DD8BB71
    archive: dist-omnianalyzer.7z | 230535743 bytes | sha256 611B2915D4CCAD86F6DC08F31E64C772DCFB3F3E418305E54C93A61265635279
    head: 691c94d, run 48972178579 (suite 7254 passed, 71 skipped, 6 xfailed in
      1388.88s; 7331 cases; ui 0 of 8 failing; build job success)
    exe: dist\OmniAnalyzer\OmniAnalyzer.exe 30057265 bytes | dist files: 2278 | 903486987 bytes
    the numbers above are the run's own gate-logs/packaging.txt, and the release asset
    was downloaded again from its public link and hashed to the same sha256
    measured on the tree, same head 691c94d:
      omni version          -> omni 0.1.8 (engine 0.1.0)
      omni-desktop --version -> OmniAnalyzer 0.1.8
      omni-desktop --check   -> OmniAnalyzer 0.1.8: دفتر أستاذ تجريبي • 36 صفًا • 6 عمودًا • 13 تبويبًا • المظهر light
      window.tabs.count()    -> 13 (الرئيسية، القوالب، استيراد، البيانات، التصميم، لوحات،
                                التحليل، المراجعة، الفحص والضمان، كشف البنك والمطابقة،
                                مقارنة المصادر، الخبراء المعتمدون، قفل الشهر)
    OMNI-STARTUP-ENTER ... writable=True
    uninstaller exit=0 | the uninstaller removed the installed exe
    The Start Menu shortcut is NOT measured by that step. It is always created by
    [Icons] ({group}\OmniAnalyzer and {group}\Uninstall OmniAnalyzer, with
    DefaultGroupName=OmniAnalyzer); the optional one is the desktop shortcut
    (task desktopicon, unticked by default).
  measured_theme, Windows, same run: a theme switch costs 176, 187, 181, 183 and
    178 ms over five windows, setStyleSheet 134-140 ms of it, zero SUBSTITUTED
    lines, 3 named families and 4 available on the machine. setStyleSheet as it
    ships 22.6 ms against 22.3 ms with no font-family at all.
  project, Windows, same run: created in the real user folder, manifest.json 275
    bytes on disk, no .creating-* staging folder left, and a second process
    reopened it and read 30 rows (datasets=1 objects=1).
  exe, Windows, same run: OMNI-STARTUP-ENTER writable=True and a window title for
    --check, for a csv and for a pdf.

delta:
  the corpus now draws Arabic with the bundled Arabic face and Latin text with the
  Latin face, so the fixture is one document on every platform instead of a
  different one wherever DejaVu is missing. The font URL is now written in CSS
  spelling, so a Windows path no longer loses its separators.
fixed:
  - three annotations named things their own module never imported: `Any` in
    reporting/html.py and reporting/word.py, and `OmniError` in imports/service.py,
    which imported only `OmniValueError`. ruff reports all three as F821 and they
    are fixed by importing the names (commit 447007f). What makes this worth
    recording is that nothing failed: the tree keeps its annotations as strings
    (`from __future__ import annotations`), and a string annotation is never
    evaluated, so a wrong name inside one is invisible to every test that only
    calls the function. The suite was green with a broken annotation for as long as
    the annotation has existed. `make test` is not a type gate; `ruff check` and
    `mypy` are, and neither was part of the build. The lint gate now runs green on
    its own commit, which is the only reason this was ever found.
  - a version row could record a hash that describes its source file instead of the
    bytes stored for it; the report then hashed the stored file, compared it with
    the row and refused a healthy project. The row is held at write time now:
    `commit` refuses a `content_hash` that is not the stored object's own key
    (`OMNI-STORE-067`), and old rows are repaired by `repair_content_hashes`, which
    reads the stored bytes first, so a corrupt object fails before any row is
    touched. `report build` repairs before it reads, and the CLI prints every
    repaired row with its dataset, version number and both hashes, because a silent
    edit to a stored record is not allowed. The lesson generalises to every hash
    path in the tree, the oplog and the audit log included: a hash column must
    describe the bytes that are stored, never the bytes that were read, and a check
    that compares one against the other has to say which of the two it trusts.
not_tested_on_windows:
  nothing in this file is Linux-only any more. What is still unmeasured on Windows
  is what the run does not touch: a real desktop session (the gates build windows
  offscreen), the installer's wizard pages as a person sees them, and the Start
  Menu shortcut as a file on disk.
known_open:
  - the unruled-table finder is sensitive to the spacing of the face (see
    measured). DejaVu on Linux and IBM Plex Sans on Windows draw the same fixture
    and only the Windows one finds no table. A real user file drawn in a face with
    tighter spacing can be missed the same way.
  - a page whose rules form two separate grids is now refused the rule grid, but
    the paragraph a heading rule swallows is still swallowed (6x4 instead of 5x4).
    The fix that repaired it also changed a real document from 23x7/21x7 to
    17x9/15x11 and was reverted.
  - build_nested_table reads 7x4 on Linux and 7x5 with IBM Plex Sans: the finder
    adds a fifth column that holds no text. Trimming trailing empty columns moved
    a real document from 15x8 to 15x7 and still did not fix it; reverted.
  - text copied out of an exported PDF is shaped Arabic in visual order
    ('يكيرملأ ا نولاجلا' for 'الجالون الأمريكي'): the page is right, the copy is
    reversed.
  - the temporary-folder notice is not in the interface yet.
  - a table column with no text is not reported to the user as dropped.

## سجل البناء (قرارات ونِتائج مقاسة)

- 2026-12-10 · هاش النسخة: الغلطة كانت في مكان واحد (تسجيل هاش المصدر في صف النسخة)؛ اتفحصت ٨ مسارات هاش تانية (oplog · signing · provenance · project_file · store · cache · table_report) وهي متسقة، مغطاة بـ71 اختبار.
