r"""DF-10: the LibreOffice profile argument is a file URI, not a glued path.

على لينكس `f"file://{profile}"` بيطلع `file:///tmp/...` بالصدفة، لأن المسار نفسه
بيبدأ بشرطة. على ويندوز المسار `C:\\Users\\...`، فالناتج `file://C:\\Users\\...`
وده مش URI: LibreOffice بيتجاهل البروفايل الخاص ويرجع لبروفايل المستخدم، فتحويلين
في نفس اللحظة بيتخانقوا على نفس الملف. الاختبار ده بيثبت الشكل الصحيح على
المنصتين من غير ما يحتاج LibreOffice ولا ويندوز.
"""

from __future__ import annotations

from pathlib import Path, PureWindowsPath

from omni.reporting.pdf import _user_installation


def test_df10_the_profile_argument_is_a_three_slash_file_uri(tmp_path: Path) -> None:
    profile = tmp_path / "omni-libreoffice-abc123"
    argument = _user_installation(profile)
    assert argument == f"-env:UserInstallation={profile.as_uri()}"
    assert argument.startswith("-env:UserInstallation=file:///")
    assert "\\" not in argument


def test_df10_a_windows_path_gets_the_uri_form_and_not_the_glued_one() -> None:
    """الشكل اللي كان بيتولد على ويندوز، والشكل اللي لازم يتولد."""
    windows = PureWindowsPath("C:/Users/runneradmin/AppData/Local/Temp/omni-libreoffice-abc")
    glued = f"file://{windows}"
    assert glued == "file://C:\\Users\\runneradmin\\AppData\\Local\\Temp\\omni-libreoffice-abc"
    assert windows.as_uri() == (
        "file:///C:/Users/runneradmin/AppData/Local/Temp/omni-libreoffice-abc"
    )
