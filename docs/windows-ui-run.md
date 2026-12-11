# تشغيل واجهة OmniAnalyzer على ويندوز ١٠/١١ حقيقي — الأوامر واللي لازم يتسجّل

البند **P17-21** في السجل بيطلب تشغيل سويت الواجهة والسكرين شوتس على ويندوز
حقيقي، أو — لو مش ممكن — كتابة «لم يُختبر» بالأوامر بالظبط. الملف ده هو الجزء
التاني: الأوامر، والدليل المطلوب، واللي بيتحقق منه فعلًا.

**الحالة: لم يُختبر.** مفيش سجل في الشجرة لتشغيل واجهة ولا سكرين شوتس على جهاز
ويندوز حقيقي. اللي موجود:

- `.github/workflows/windows.yml` — شغل يدوي (`workflow_dispatch`)، على
  `windows-2022`، بـ`QT_QPA_PLATFORM=offscreen`. بيشغّل ملفات الواجهة والثيم
  ملف-ملف (٨ ملفات في `ui-windows`) وبيرفع اللوجات، بس **مش** بيشغّل
  `tests/test_ui_screenshots.py` ولا بينتج صور.
- الـoffscreen مش بديل عن الفحص البصري: عنوان النافذة والخطوط والـRTL
  والهوامش ما بتتقاسش من غير شاشة. ده مكتوب في نفس الـworkflow.

## الأوامر (على ويندوز ١٠/١١ حقيقي، PowerShell)

```powershell
git config --global core.autocrlf false
git config --global core.eol lf
git clone https://github.com/muhamed19970103-wq/omnianalyzer-platform.git
cd omnianalyzer-platform
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r packaging/requirements-win-build.txt
python -m pip install -e ".[dev]"
python -m pip install pytest-timeout

# ١) سويت الواجهة كاملة، ملف-ملف، عشان الملف اللي بيتعلّق يتسمى
python scripts/check_ui_gate_lists.py
$files = @(Get-ChildItem tests -Filter 'test_ui_*.py' | ForEach-Object { $_.FullName })
foreach ($f in $files) {
  python -m pytest -v --timeout=180 --timeout-method=thread --durations=10 $f
  Write-Host "$f exit=$LASTEXITCODE"
}

# ٢) السكرين شوتس (LTR/RTL × لايت/دارك/هاي-كونتراست) على شاشة حقيقية
python -m pytest tests/test_ui_screenshots.py -v
python scripts/ui_screens.py --out artifacts\screens

# ٣) تسجيل البيسلاين بعد التشغيل
python scripts/check_baseline.py --job ui-windows --test-log @(Get-ChildItem -Filter 'ui-*.log')
```

## اللي لازم يتسجّل في التقرير

| # | الدليل | إزاي يتحقق |
| --- | --- | --- |
| ١ | نسخة ويندوز والجهاز | `winver` + `systeminfo` |
| ٢ | عدد ملفات الواجهة اللي اتشغّلت وعدد الفاشلة | سطر `ui files failing: N of M` |
| ٣ | صور LTR/RTL × ٣ ثيمات | ملفات PNG في `artifacts/screens` بأسماء الشاشة والثيم |
| ٤ | الفحص البصري: عنوان النافذة، الخط، اتجاه الأعمدة | صورة + جملة واحدة لكل شاشة |
| ٥ | أي ملف اتعلّق واسمه | لوج الملف من `--timeout=180` |

**مفيش رقم في الجدول ده بيتكتب من غير تشغيل.** لحد ما حد يشغّل الأوامر دي على
جهاز ويندوز ويسجّل الصور، البند بيفضل «لم يُختبر» في السجل.
