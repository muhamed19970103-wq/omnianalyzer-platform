# التغليف التجاري والترخيص والتحديث الموقّع — دليل الوصل والتشغيل

هذا الملف هو المرجع الوحيد لما أُضيف في هذه الجولة (بنود P15-7 / P15-8 / P15-17، ووصل
وحدة الترخيص بالواجهة). كل ملف جديد مذكور هنا، وكل سطر يجب أن يُضاف في ملف موجود مذكور
بالرقم، ولم يُعدَّل أي ملف خارج `packaging/` و`commercial/` والنقاط الموضّحة أدناه.

الكوميت المرجعي: `8664905` (ملف `COMMIT` في الحزمة).

---

## 1. ما أُضيف، وملف واحد لكل مسؤولية

### 1.1 الترخيص (وصل الوحدة بالواجهة)

| الملف | ما يفعله |
|---|---|
| `src/omni/commercial/state.py` | مكان كل ما يخص التثبيت: الترخيص، النسخة التجريبية، التحديثات، سجل الإصدارات. `%LOCALAPPDATA%\OmniAnalyzer` على ويندوز، و`OMNI_STATE_DIR` للاختبارات. |
| `src/omni/commercial/activation.py` | يحوّل ثلاثة أشياء (ملف ترخيص موقّع، مفتاح تفعيل، سجل تجريبي) إلى حالة واحدة `LicenceStatus` تقرأها الشاشة. **لا يكتب شيئًا إلا بعد التحقق.** |
| `src/omni/commercial/licence_ui.py` | شارة الترخيص، شارة الإصدار، شاشة التنشيط، شاشة التحديث، شاشة سجل الإصدارات. |
| `src/omni/commercial/wiring.py` | `attach(window, context)` — نداء واحد يضع الشارتين والقائمة على أي نافذة. |

الوحدة القديمة `src/omni/commercial/licence.py` (HMAC محلي) لم تُحذف ولم تُغيَّر: ما زالت
هي من يكتب النسخة التجريبية، لكن الترخيص المدفوع يُتحقق منه بـ`omni/licensing` (Ed25519)
لأنه الموقّع فعلاً. `activation.resolve_status` هو الذي يرجّح: ترخيص موقّع أولاً، ثم تجريبي.

### 1.2 التحديث الموقّع

| الملف | ما يفعله |
|---|---|
| `src/omni/commercial/signing.py` | توقيع/تحقق Ed25519 على بايتات المانيفست المضبوطة (نفس `canonical` بتاع الترخيص). |
| `src/omni/commercial/updates.py` | مانيفست **v2 موقّع**: الشكل، ترتيب الفحوص، الرفض المسمّى (unsigned / untrusted_key / bad_signature / malformed / incompatible). دالة `read_notice` القديمة (v1) باقية كما هي. |
| `src/omni/commercial/updater.py` | تنزيل مقسّم مع استكمال، تحقق SHA-256، فك آمن ضد الخروج من المجلد، تثبيت ذرّي بـrename مع rollback، سجل إصدارات JSONL، `apply_pending` عند الإقلاع، `rollback_last`، `prune_backups`. |
| `packaging/tools/make_update_manifest.py` | أداة الناشر: `keygen` و`sign` و`verify`. |
| `packaging/update-manifest.example.json` | مانيفست حقيقي (موقّع بمفتاح مثال) لشكل الملف. |

### 1.3 المثبت

| الملف | ما يفعله |
|---|---|
| `packaging/wix/OmniAnalyzer.wxs` | MSI لكل المستخدمين (per-machine، يحتاج رفع صلاحية). |
| `packaging/wix/OmniAnalyzer-peruser.wxs` | MSI للمستخدم الحالي (per-user، بدون رفع صلاحية). |
| `packaging/wix/license.rtf` | صفحة الترخيص في المثبت (عربي + إنجليزي، مُرمّزة `\u`). |
| `packaging/build-msi.ps1` | بناء الاثنين + `wix msi validate` + فحص تركيب صامت اختياري. |

---

## 2. نقاط الوصل في الملفات الموجودة (بالسطر، ولم تُعدَّل)

الأسطر من الكوميت `8664905`. لتأكيدها بعد أي تغيير:

```powershell
git grep -n "window = main_window" -- src/omni/desktop.py
git grep -n "app, window, facts = build_window" -- src/omni/desktop.py
git grep -n "from omni.ui.app import" -- src/omni/desktop.py
```

### 2.1 استيراد واحد — `src/omni/desktop.py` بعد السطر 29

```python
from omni.commercial.state import UpdatePaths, state_root
from omni.commercial.updater import apply_pending
from omni.commercial.wiring import CommercialContext, attach
```

### 2.2 نداء واحد — `src/omni/desktop.py` بعد السطر 159 (بعد قوس `main_window(...)` المُغلق)

```python
    commercial = attach(
        window,
        CommercialContext(
            version=__version__,
            root=state_root(),
            manifest=Path(os.environ["OMNI_UPDATE_MANIFEST"])
            if os.environ.get("OMNI_UPDATE_MANIFEST")
            else None,
            target=Path(sys.executable).resolve().parent,
        ),
    )
    if arguments.check:
        facts["licence"] = commercial.status.state
```

`attach` يعيد كائنًا فيه `badge` و`version_badge` و`menu` و`activation_dialog`، ويُبقي
مرجعًا للشارة حتى تتحدّث بعد التنشيط. `target` هو مجلد التثبيت الذي سيُستبدل عند التحديث
(مجلد الـexe نفسه).

### 2.3 خطاف الإقلاع — `src/omni/desktop.py` قبل السطر 209 داخل `_run`

```python
def _apply_pending_update() -> None:
    """ثبّت تحديثًا جُهّز في التشغيل السابق، قبل أن تُفتح أي نافذة."""
    try:
        record = apply_pending(UpdatePaths(state_root()))
    except Exception as error:  # لا يجوز أن يمنع فشل التحديث فتح البرنامج
        log_startup(f"OMNI-UPDATE-FAILED {type(error).__name__}: {error}")
        return
    if record is not None:
        log_startup(f"OMNI-UPDATE-{record.result.upper()} {record.version}")
```

ويُستدعى كأول سطر في `_run` (السطر 208 حاليًا، قبل `app, window, facts = build_window(argv)`).
السبب: ويندوز لا يسمح بتبديل مجلد برنامج شغّال، فالتحديث يُنزَّل ويُجهَّز أثناء العمل ثم
يُثبَّت في الإقلاع التالي حين لا يكون أي ملف من البرنامج مفتوحًا.

### 2.4 `src/omni/ui/window.py` — لا تغيير مطلوب

`attach` يعمل على `MainWindow` كما هو: الشارتان تُضافان بـ`statusBar().addPermanentWidget`
والقائمة بـ`menuBar()`. السطر 110 (`self.statusBar().showMessage(self.status_text())`) يبقى
كما هو: الشارة دائمة، ورسالة الحالة مؤقتة، ولا تتنازعان. مُثبت باختبار على النافذة الحقيقية:
`tests/test_commercial_licence_ui.py::test_the_real_main_window_carries_the_badges`.

إن أراد أحد لاحقًا ضم كلمة الترخيص إلى `status_text()` (السطر 169) فذلك تجميل لا وظيفة:
المعلومة موجودة في الشارة، وتكرارها في نص الحالة يجعل الرسالة المؤقتة تمسحها.

---

## 3. الترخيص: الشكل والسلوك

### 3.1 مفتاح التفعيل

```
OMNI1.<key_id>.<payload base64url>.<signature base64>
```

`payload` هو نفسه محتوى ملف الترخيص (`licence_id`, `holder`, `edition`, `issued`,
`expires`, `features`)، والتوقيع Ed25519 على نفس البايتات المضبوطة. المفتاح ليس خطة
أضعف من الملف: هو نفس المستند في سطر واحد. المفتاح الخاص لا يدخل الريبو ولا البناء.

### 3.2 من أين يُقرأ

| الملف | المعنى |
|---|---|
| `%LOCALAPPDATA%\OmniAnalyzer\licence.json` | الترخيص الموقّع (يُكتب فقط بعد تحقق ناجح). |
| `%LOCALAPPDATA%\OmniAnalyzer\trial.json` | بداية النسخة التجريبية (30 يومًا). |
| `%LOCALAPPDATA%\OmniAnalyzer\keys\<key_id>.pub` | المفتاح العام الموثوق (PEM أو 32 بايت base64). بدونه كل ترخيص يُرفض بـ`untrusted_key`. |

متغير `OMNI_LICENSING_KEYS` يستبدل مجلد المفاتيح (شبكة داخلية، أو اختبار).

### 3.3 السلوك عند الانتهاء

| الحالة | الشارة | ما يحدث |
|---|---|---|
| `valid` | «ترخيص ساري حتى …» (أخضر) | لا شيء. |
| `trial` | «تجريبي: باقٍ N يومًا» (أزرق، وأصفر في آخر 7 أيام) | لا شيء. |
| `expired` | «انتهى الترخيص» (أحمر) | البرنامج يفتح **للعرض فقط**، وشاشة التنشيط تُفتح برسالة الترخيص نفسها، وكل الأعلام محجوبة (`decide()` ترجع `blocked` = كل `Feature`). |
| `missing` | «بدون ترخيص» (أصفر) | شاشة التنشيط تُعرض مع زر «ابدأ النسخة التجريبية». |
| `bad_signature` / `untrusted_key` / `malformed` | «ترخيص غير صالح» (أحمر) | نفس سلوك `expired`، والرسالة تقول السبب وطريقة الإصلاح. |

الفرض الفعلي على الميزات عبر `omni.commercial.activation.require(status, Feature.X)` التي
ترمي `FeatureNotLicensedError` (كود `OMNI-LICENCE-001`) بنفس كلمات الشاشة. مواضع النداء
المقترحة (لم تُعدَّل، لأنها خارج نطاق هذه الجولة): تصدير التقرير، التشغيل المجدول، الـAPI،
الخدمة، الإضافات، وOCR.

---

## 4. التحديث الموقّع: الدورة الكاملة

### 4.1 شكل المانيفست (v2)

```json
{
  "format": "omni-update",
  "manifest_version": 2,
  "key_id": "OMNI-2026",
  "algorithm": "ed25519",
  "payload": {
    "version": "0.2.0",
    "channel": "stable",
    "released": "2026-12-20",
    "notes_ar": "…",
    "url": "https://downloads.example/OmniAnalyzer-0.2.0.zip",
    "file_name": "OmniAnalyzer-0.2.0.zip",
    "size": 31415926,
    "sha256": "<64 hex>",
    "min_version": "0.1.0"
  },
  "signature": "<base64>"
}
```

التوقيع يغطي **كل** حقول `payload`: الرقم، والرابط، والبصمة، والحجم، والملاحظات. تعديل أي
حقل يُرفض بـ`bad_signature`. مانيفست `manifest_version: 1` (بلا توقيع) يُرفض بـ`unsigned`
ولا يُنزَّل شيء.

### 4.2 الدورة

1. **فحص**: `read_signed_manifest(path, trusted, current=__version__)` — يرجع
   `available` / `current` / `missing` / `unsigned` / `untrusted_key` / `bad_signature` /
   `malformed` / `incompatible`.
2. **تنزيل**: `download_update(manifest, folder)` — مقسّم (256 كيلوبايت)، يستكمل من
   `*.part` بـ`Range`، ويعيد البدء لو تجاهل السيرفر المدى، ويتحقق من الحجم والبصمة،
   ويمسح الملف عند عدم التطابق.
3. **تجهيز**: `stage_update(downloaded, manifest, staging)` — بصمة مرة ثانية، فك آمن
   (يرفض `..` والمسارات المطلقة والروابط الرمزية)، ثم `mark_pending(...)`.
4. **تثبيت ذرّي عند الإقلاع**: `apply_pending(paths)` — نقل المجلد الحالي إلى
   `updates/backups/`، ثم نقل المجهّز إلى مكانه؛ لو فشل النقل الثاني تُرجَع النسخة القديمة
   ويُكتب في السجل `rolled-back`، والاستثناء يقول هل رجعت أم تحتاج إرجاعًا يدويًا.
5. **سجل**: سطر JSONL لكل محاولة (`installed` / `rolled-back` / `failed` / `skipped`) في
   `updates/history.jsonl`، و`updates/installed.json` يقول ما هو مثبت الآن ومن أين رجع.
6. **رجوع**: `rollback_last(paths, target)` يعيد النسخة السابقة، و`prune_backups(paths, keep=2)`
   يحتفظ بأحدث نسختين.

### 4.3 قيود مذكورة بصراحة

- التثبيت في `Program Files` يحتاج رفع صلاحية لتبديل المجلد. التثبيت للمستخدم الحالي
  (per-user MSI) يعمل بدونها. النسخة العامة: إما تحديث بصلاحية، أو إعادة تثبيت MSI.
- المجلد `%LOCALAPPDATA%\OmniAnalyzer` (الترخيص، المشاريع، السجل) **لا يُمَس** في أي خطوة،
  ولا يذكره المثبت في أي مكوّن أو `RemoveFolder`. مُختبر في
  `tests/test_commercial_update_install.py::test_the_users_data_folder_is_never_touched`.

---

## 5. البناء على ويندوز، خطوة بخطوة

### 5.1 مرة واحدة: المتطلبات

```powershell
python --version                     # 3.12
winget install Microsoft.DotNet.SDK.8
dotnet tool install --global wix --version 5.0.2
wix extension add -g WixToolset.UI.wixext/5.0.2
```

**لماذا 5.0.2 وليس الأحدث:** WiX 7 (و6) يرفض العمل قبل قبول اتفاقية رسوم الصيانة
(Open Source Maintenance Fee)، أي أنه ليس مجانيًا للاستخدام التجاري. 5.0.2 آخر إصدار
يبني بدون ذلك، وهو المثبّت في `build-msi.ps1`.

### 5.2 التطبيق + المثبتان

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-msi.ps1
```

السكربت: PyInstaller ← فحص وجود `dist\OmniAnalyzer\OmniAnalyzer.exe` ← بناء MSI عام ←
بناء MSI للمستخدم ← `wix msi validate` للاثنين ← طباعة المسار والحجم وSHA-256.

الفحص الحقيقي (تركيب صامت + تشغيل + إزالة + التأكد أن مجلد بيانات المستخدم باقٍ):

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-msi.ps1 -SkipBuild -SmokeTest
```

تركيب صامت يدوي:

```powershell
msiexec /i dist\OmniAnalyzer-0.1.0-x64-peruser.msi /qn /norestart /l*v %TEMP%\omni-msi.log
& "$env:LOCALAPPDATA\Programs\OmniAnalyzer\OmniAnalyzer.exe" --version
msiexec /x dist\OmniAnalyzer-0.1.0-x64-peruser.msi /qn /norestart
```

### 5.3 الترقية فوق نسخة قديمة

```powershell
msiexec /i dist\OmniAnalyzer-0.2.0-x64.msi /qn /norestart
```

`MajorUpgrade` بـ`Schedule="afterInstallValidate"` يشيل النسخة القديمة أولاً. بيانات
`%LOCALAPPDATA%` تبقى، والترخيص يبقى، والمشاريع تبقى. الرقم الجديد يُكتب في
`HKLM\Software\OmniAnalyzer\Version` (أو `HKCU` في نسخة المستخدم).

### 5.4 مفتاح التوقيع (مرة واحدة، على جهاز الناشر)

```powershell
python packaging\tools\make_update_manifest.py keygen --key-id OMNI-2026 --out keys
```

- `keys\OMNI-2026.private.pem` — **لا يدخل الريبو، ولا البناء، ولا الحزمة**. نسخة احتياطية
  offline. لو ضاع، كل تحديث منشور قبله يبقى صالحًا لكن لا يمكن إصدار جديد بنفس المفتاح.
- `keys\OMNI-2026.pub` — يُنسخ إلى تثبيت كل عميل في
  `%LOCALAPPDATA%\OmniAnalyzer\keys\OMNI-2026.pub` (أو يُضمَّن في الحزمة ويُنسخ عند أول
  تشغيل). بدونه: كل ترخيص وكل تحديث يُرفض بـ`untrusted_key`.

### 5.5 إصدار تحديث

```powershell
# 1) حزمة التطبيق الجديدة (نفس مخرجات PyInstaller مضغوطة)
Compress-Archive -Path dist\OmniAnalyzer\* -DestinationPath dist\OmniAnalyzer-0.2.0.zip -Force

# 2) المانيفست الموقّع
python packaging\tools\make_update_manifest.py sign ^
  --archive dist\OmniAnalyzer-0.2.0.zip ^
  --version 0.2.0 ^
  --url https://downloads.example/OmniAnalyzer-0.2.0.zip ^
  --notes "إصلاح الطباعة" ^
  --min-version 0.1.0 --released 2026-12-20 ^
  --key-id OMNI-2026 --private-key keys\OMNI-2026.private.pem ^
  --out dist\update.json

# 3) تحقق كما يفعل العميل
python packaging\tools\make_update_manifest.py verify dist\update.json --keys keys --current 0.1.0
```

الخطوة 3 تطبع `"state": "available"` وتخرج بكود 0، أو تخرج بكود 1 مع سبب الرفض.

### 5.6 ترخيص لعميل

```powershell
python -m omni.cli.main licence mint --help     # الأمر الموجود من P14-8
```

أو بالمفتاح القصير من نفس البنود:

```python
from datetime import date
from omni.commercial.activation import encode_key
from omni.licensing.models import Edition, LicenceClaims

claims = LicenceClaims(
    licence_id="LIC-20261209120000",
    holder="شركة النيل للمقاولات",
    edition=Edition.PROFESSIONAL,
    issued=date(2026, 12, 9),
    expires=date(2027, 12, 9),
)
print(encode_key(claims, private_pem, key_id="OMNI-2026"))
```

---

## 6. الاختبارات

```powershell
python -m pytest tests/test_commercial_update_signing.py tests/test_commercial_update_download.py ^
    tests/test_commercial_update_install.py tests/test_commercial_activation.py ^
    tests/test_commercial_licence_ui.py -q
```

| الملف | ما يثبته |
|---|---|
| `test_commercial_update_signing.py` | توقيع صحيح يُقبل؛ تعديل الرقم أو الملاحظات أو البصمة أو الرابط يُرفض؛ مفتاح غير موثوق يُرفض بالاسم؛ مانيفست v1 غير موقّع يُرفض؛ نسخة أحدث/أقدم؛ `min_version`. |
| `test_commercial_update_download.py` | تنزيل كامل على سيرفر HTTP حقيقي؛ استكمال بعد قطع (`Range: bytes=100-` مُثبت من السيرفر)؛ سيرفر يتجاهل المدى؛ بصمة غلط تمسح الملف؛ تنزيل ناقص يُرفض ويُحفظ للاستكمال؛ `resume=False`. |
| `test_commercial_update_install.py` | تبديل المجلد؛ **فشل التبديل الثاني يُرجع النسخة القديمة**؛ فشل الإرجاع يقول مكان النسخة؛ أرشيف يخرج من المجلد يُرفض؛ بصمة أرشيف متغيرة؛ تحديث معلّق يُثبَّت عند الإقلاع؛ تجهيز ضائع يُتخطى؛ رجوع لإصدار سابق؛ تقليم النسخ؛ **مجلد بيانات المستخدم لا يتأثر**. |
| `test_commercial_activation.py` | مفتاح صحيح يُفعّل ويُكتب؛ مفتاح معدّل/مفتاح غريب لا يكتب شيئًا؛ ملف منتهي يُرفض؛ منتهي = عرض فقط + كل الأعلام محجوبة؛ تجريبي مرة واحدة؛ الترخيص يرجّح على التجريبي؛ `require` يرمي `OMNI-LICENCE-001`. |
| `test_commercial_licence_ui.py` | الشارة والكلمات واللون؛ نقرة تفتح التنشيط؛ التنشيط بالمفتاح والملف من الواجهة؛ رفض المفتاح المعدّل برسالة؛ `attach` على `QMainWindow` وعلى **`MainWindow` الحقيقي**؛ التحديث الموقّع يُعرض؛ العامل ينزّل ويتحقق ويجهّز؛ سجل الإصدارات. |

نتيجة التشغيل في هذه الجولة: **76 اختبارًا، صفر فشل** (انظر `packaging/TEST-RUN.txt`)،
و`ruff check` نظيف على `src/omni/commercial` وملفات الاختبار الجديدة.

---

## 7. ما لم يُتحقق منه هنا، وبصراحة

1. **لم يُبنَ MSI فعليًا في بيئة العمل هذه.** WiX 5.0.2 رُكّب وشُغِّل على الملفين، ورفض
   فقط عند فحص `Directory/@Name` (`WIX0389`)، وهو فحص يعتمد على مسارات ويندوز ويرفض أي
   اسم مجلد على لينكس — حتى المثال القياسي من توثيق WiX. بقية الملف مقبولة من المترجم
   (لا أخطاء أخرى). البناء النهائي لازم يكون على ويندوز بأمر واحد: `packaging\build-msi.ps1`.
2. **واجهة المثبت بالإنجليزية.** WiX لا يشحن ترجمة عربية لواجهة `WixUI`، فالواجهة
   الافتراضية إنجليزية بينما اسم المنتج وصفحة الترخيص ورسائل شروط التثبيت عربية. الترجمة
   الكاملة تحتاج ملف `ar-SA.wxl` كامل لواجهة WiX (خارج نطاق هذه الجولة).
3. **لا توقيع كود على الـMSI.** بقرار محمد المسجّل في `docs/phase14-15-checklist.md`
   (P15-9 مسحوب)، فـSmartScreen سيحذّر أول تشغيل. توقيع المانيفست شيء آخر ومطبَّق.
4. **التحديث في `Program Files`** يحتاج صلاحية لتبديل المجلد؛ للمستخدم العادي الطريق هو
   نسخة per-user أو إعادة تثبيت الـMSI.
5. **الفرض على مستوى المحرك** (`require`) غير موصول بمواضع النداء، لأنها خارج الملفات
   المسموح تعديلها في هذه الجولة؛ القائمة في القسم 3.3.

---

## 8. ملاحظات أمنية

- المفتاح الخاص لا يُقرأ على جهاز العميل: ما يُشحن `*.pub` فقط، والتحقق لا يحتاج إنترنت.
- توقيع المانيفست يغطي الرابط والبصمة والحجم، فلا يمكن استبدال الحزمة بحزمة أخرى حتى لو
  سيطَر أحد على مجلد التنزيل أو على الشبكة.
- فك الأرشيف يرفض `..` والمسارات المطلقة والروابط الرمزية، فلا يكتب خارج مجلد التثبيت.
- أي محاولة تنشيط فاشلة لا تكتب شيئًا: التثبيت الذي يعمل لا يمكن أن يتوقف بفعل مفتاح غلط.

---

## 9. لقطات الشاشة من التشغيل الفعلي

صُوِّرت من نفس الكود في هذا التسليم (نافذة Qt مع الثيم الفاتح الحقيقي، `QT_QPA_PLATFORM=offscreen`):

| الملف | الحالة |
| --- | --- |
| `packaging/screenshots/statusbar-01-no-licence.png` | تثبيت جديد بدون ترخيص: الشارة "بدون ترخيص" بلون تحذيري |
| `packaging/screenshots/statusbar-02-trial.png` | تجربة جارية: "تجريبي: باقٍ 26 يومًا" + شارة الإصدار `0.2.0` |
| `packaging/screenshots/statusbar-03-expired.png` | ترخيص منتهٍ في 2026-12-08: الشارة "انتهى الترخيص" باللون الأحمر |
| `packaging/screenshots/activation-dialog.png` | شاشة التنشيط وقد عبّأت حالة الانتهاء باسم الجهة وتاريخ الانتهاء |
| `packaging/screenshots/history-dialog.png` | سجل الإصدارات (فارغ في تثبيت جديد) |
