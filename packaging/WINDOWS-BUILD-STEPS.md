# خطوات بناء نسخة ويندوز (P15-7 / P15-8) — بالحرف

الملف ده جوه حزمة السورس نفسها، ومكتوب للي هيشغّل البناء على ويندوز (وكيل Wine
أو جهاز محمد). كل أمر هنا مكتوب زي ما هو، والملفات اللي بيشاور عليها كلها موجودة
في نفس الحزمة.

## قبل ما تبدأ

| المطلوب | الفحص |
| --- | --- |
| ويندوز 10 أو 11، 64-بت | — |
| بايثون 3.12 | `python --version` |
| NSIS (للمثبت فقط) | `makensis /VERSION` |
| مساحة فاضية ~3 جيجا | — |
| اتصال نت (لسحب الحزم) | — |

## صفر: اتأكد إن الحزمة هي الكوميت الصح

```powershell
type COMMIT
```

لازم تشوف `sha:` و`short:` و`oneline:` — لو الملف مش موجود، الحزمة مش من
`scripts/make_source_zip.sh` ومالهاش قيمة.

## الطريق السريع (سكربت واحد بيعمل كل حاجة)

```powershell
cd C:\omni-build\omnianalyzer
powershell -ExecutionPolicy Bypass -File packaging\build-win.ps1
```

السكربت بيعمل أربع خطوات بالترتيب وبيفحص كل واحدة قبل اللي بعدها: بيئة بناء
`.venv-win`، الحزم المثبّتة من `packaging\requirements-win-build.txt` بـ
`--only-binary`، بعدها PyInstaller، بعدها NSIS. وفي الآخر بيطبع مسار ملف
الإعداد وحجمه وSHA256.

## الطريق اليدوي (لو السكربت وقف في حاجة)

```powershell
cd C:\omni-build\omnianalyzer
python -m venv .venv-win
.\.venv-win\Scripts\python -m pip install --upgrade pip
.\.venv-win\Scripts\pip install -e ".[ui]"
.\.venv-win\Scripts\pip install pyinstaller==6.11.1
.\.venv-win\Scripts\pyinstaller packaging\omnianalyzer.spec --noconfirm
```

الناتج: `dist\OmniAnalyzer\OmniAnalyzer.exe`.

## فحص الإقلاع (ده اللي بيثبت إن البناء شغال، مش بس اتبنى)

```powershell
$exe = Get-ChildItem -Path dist -Recurse -Filter OmniAnalyzer.exe | Select-Object -First 1
$env:QT_QPA_PLATFORM = 'offscreen'
$out = Join-Path $env:TEMP 'version.txt'
$err = Join-Path $env:TEMP 'version.err.txt'
$p = Start-Process -FilePath $exe.FullName -ArgumentList '--version' -NoNewWindow -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
if (-not $p.WaitForExit(90000)) { $p.Kill(); throw "exe didn't exit in 90s" }
"exit code: $($p.ExitCode)"
"version output: " + (((Get-Content $out -Raw) + " " + (Get-Content $err -Raw)) -replace '\s+',' ').Trim()
```

**المطلوب في الناتج:** `OmniAnalyzer 0.1.0`. لو طلع أي حاجة تانية، ابعت الناتج
زي ما هو وبلاش تكمل للمثبت.

## المثبت (P15-8)

```powershell
makensis packaging\installer.nsi
```

الناتج: `dist\OmniAnalyzer-Setup-0.1.0.exe`. التثبيت الصامت للفحص:

```powershell
Start-Process .\dist\OmniAnalyzer-Setup-0.1.0.exe -ArgumentList '/S' -Wait
& "$env:PROGRAMFILES64\OmniAnalyzer\OmniAnalyzer.exe" --version
```

بعد الفحص، شيل التثبيت:

```powershell
& "$env:PROGRAMFILES64\OmniAnalyzer\uninstall.exe" /S
```

## إيه اللي يترجع ليّا

1. ناتج خطوة فحص الإقلاع (السطرين: exit code وversion output) — نص زي ما هو.
2. `(Get-FileHash dist\OmniAnalyzer-Setup-0.1.0.exe -Algorithm SHA256).Hash`
3. حجم `dist\OmniAnalyzer` كله: `(Get-ChildItem dist\OmniAnalyzer -Recurse -File | Measure-Object Length -Sum).Sum`
4. لو حجم المثبت أقل من 19 ميجا ابعته، ولو أكبر ابعت الحجم والهاش بس وأنا أرتّب النقل.

## حاجات متوقعة مش أعطال

- **البناء غير موقّع** بقرار محمد (التوقيع مسحوب). ويندوز هيطلّع تحذير SmartScreen
  أول تشغيل — ده متوقع، مش فشل.
- **مسار عربي أو مسافات في المسار**: لو أي أمر وقع، جرّب من `C:\omni-build` زي
  المكتوب فوق بالظبط قبل ما تشخّص أي حاجة تانية.
- **الإنترنت**: `pip install` بيسحب PySide6 (~150 ميجا) وPyInstaller؛ أول مرة
  بتاخد وقت.

## اللي **ما اتحطّش** في الحزمة وليه

`deliverables/` و`rust/target/` مش في السورس (مش متتبّعين في git). البناء
مش محتاجهم: PyInstaller بياخد `omni` من `src/` والـspec بيقول كده.
