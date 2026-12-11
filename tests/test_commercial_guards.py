"""The gates: every paid surface refuses without a licence, and opens with one.

Each surface is called for real - the workbook is written, the batch runs, the
plugin folder is scanned, the scheduler answers, the command line is invoked -
so a gate that was put in the wrong place, or after the work had already been
done, fails here instead of in a customer's installation.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from commercial_packaging_support import claims, signing_material
from omni.batch.runner import run_batch
from omni.batch.schedule import Schedule, due
from omni.cli.main import app, version
from omni.commercial import active
from omni.commercial.activation import activate_from_key, encode_key, start_trial, trusted_key_count
from omni.commercial.guards import (
    FeatureBlockedError,
    allows,
    commercial_build,
    granted,
    production_mode,
    refusal,
    require,
    require_cli,
)
from omni.commercial.state import licence_file
from omni.commercial.updater import UpdateError, checked_url, download_update
from omni.commercial.updates import UpdateManifest
from omni.extract.ocr import ocr_image
from omni.licensing.keys import TrustedKeys
from omni.licensing.mint import mint
from omni.licensing.models import Edition
from omni.licensing.verify import read_licence_file
from omni.plugins.loader import scan
from omni.reporting.model import Report
from omni.reporting.xlsx import to_xlsx
from omni.reporting.xlsx_stream import export_query, export_rows
from private_files import owner_only

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def commercial_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """This module is about the gates, so every test here runs the commercial build."""
    monkeypatch.setenv("OMNI_COMMERCIAL", "1")


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """An installation whose state folder is empty, treated as a shipped build."""
    root = tmp_path / "state"
    keys = root / "keys"
    keys.mkdir(parents=True)
    material = signing_material("OMNI-2026")
    (keys / "OMNI-2026.pub").write_bytes(material.public_pem)
    monkeypatch.setenv("OMNI_STATE_DIR", str(root))
    monkeypatch.delenv("OMNI_LICENSING_KEYS", raising=False)
    monkeypatch.delenv("OMNI_ALLOW_UNLICENSED", raising=False)
    monkeypatch.setenv("OMNI_LICENCE_MODE", "production")
    active.install(None)  # no window attached in a test: the disk decides
    return SimpleNamespace(root=root, material=material)


def activate(machine: SimpleNamespace) -> None:
    """Install a licence that is in date, through the activation path the user uses."""
    key = encode_key(
        claims(edition=Edition.ENTERPRISE, issued=date(2020, 1, 1), expires=date(2099, 1, 1)),
        machine.material.private_pem,
        key_id="OMNI-2026",
    )
    result = activate_from_key(key, machine.root, machine.material.trusted)
    assert result.status.state == "valid", result.message_ar


def install_expired(machine: SimpleNamespace) -> None:
    """Put a correctly signed licence that ran out on the machine, as a real one would be."""
    target = licence_file(machine.root)
    target.parent.mkdir(parents=True, exist_ok=True)
    document = mint(
        claims(issued=date(2020, 1, 1), expires=date(2020, 12, 31)),
        machine.material.private_pem,
        key_id="OMNI-2026",
    )
    target.write_bytes(document)


def _report() -> Report:
    return Report(title_ar="تقرير", title_en="Report", profession="محاسب قانوني", sections=())


@pytest.mark.usefixtures("machine")
def test_a_shipped_build_refuses_every_paid_surface_without_a_licence(tmp_path: Path) -> None:
    folder = tmp_path / "work"
    folder.mkdir()
    attempts = {
        "report": lambda: require("report"),
        "excel export": lambda: to_xlsx(_report(), tmp_path / "report.xlsx"),
        "batch": lambda: run_batch(folder),
        "plugins": lambda: scan(folder),
        "schedule": lambda: due(Schedule("nightly", 60), folder / "state.json"),
        "ocr": lambda: ocr_image(b""),
    }
    for surface, attempt in attempts.items():
        with pytest.raises(FeatureBlockedError) as blocked:
            attempt()
        assert blocked.value.code == "OMNI-LICENCE-002", surface
        assert "مش متاح" in blocked.value.message, surface
    assert not (tmp_path / "report.xlsx").exists()


def test_a_valid_licence_opens_every_paid_surface(machine: SimpleNamespace, tmp_path: Path) -> None:
    activate(machine)
    folder = tmp_path / "work"
    folder.mkdir()

    written = to_xlsx(_report(), tmp_path / "report.xlsx")
    assert written.is_file()
    assert run_batch(folder).outcomes == ()
    assert scan(folder).plugins == ()
    assert due(Schedule("nightly", 60), folder / "state.json") is True

    try:
        ocr_image(b"")
    except FeatureBlockedError:  # pragma: no cover - the gate must be open here
        pytest.fail("the licence grants OCR but the gate refused it")
    except Exception:  # noqa: S110 - any other failure proves the gate let the call through
        pass


def test_an_expired_licence_is_refused_even_on_a_development_machine(
    machine: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OMNI_LICENCE_MODE", "development")
    install_expired(machine)
    assert granted() == frozenset()
    assert refusal("report") is not None
    with pytest.raises(FeatureBlockedError):
        require("report")


@pytest.mark.usefixtures("machine")
def test_a_development_checkout_without_a_licence_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OMNI_LICENCE_MODE", "development")
    assert refusal("ocr") is None
    assert allows("ocr") is True
    assert granted() == frozenset()  # the licence grants nothing; the run is still a dev run
    assert to_xlsx(_report(), tmp_path / "dev.xlsx").is_file()


def test_production_mode_follows_the_environment(
    machine: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert machine.root.is_dir()
    assert production_mode() is True  # OMNI_LICENCE_MODE=production in the fixture
    monkeypatch.setenv("OMNI_LICENCE_MODE", "development")
    assert production_mode() is False
    monkeypatch.delenv("OMNI_LICENCE_MODE")
    monkeypatch.setenv("OMNI_PRODUCTION", "1")
    assert production_mode() is True
    monkeypatch.setenv("OMNI_ALLOW_UNLICENSED", "1")
    assert production_mode() is False


def test_a_trial_grants_the_core_and_not_the_paid_extras(machine: SimpleNamespace) -> None:
    start_trial(machine.root)
    assert allows("report") is True
    assert allows("batch") is True
    assert allows("ocr") is False
    assert allows("plugins") is False
    assert allows("schedule") is False


@pytest.mark.usefixtures("machine")
def test_the_command_line_refuses_a_data_group_and_runs_the_free_ones(tmp_path: Path) -> None:
    runner = CliRunner()
    free = runner.invoke(app, ["version"])
    assert free.exit_code == 0, free.output

    refused = runner.invoke(app, ["store", "stats", "--root", str(tmp_path / "store")])
    assert refused.exit_code == 2
    printed = (refused.output or "") + (getattr(refused, "stderr", "") or "")
    assert "مش متاح" in printed

    with pytest.raises(FeatureBlockedError):
        require_cli("store")
    require_cli("licence")
    require_cli("version")
    require_cli("")


def test_an_update_is_never_fetched_from_a_local_file(tmp_path: Path) -> None:
    for url in (
        "file:///etc/passwd",
        "file://server/share/update.zip",
        "ftp://example.invalid/a.zip",
    ):
        manifest = UpdateManifest(version="0.2.0", url=url, sha256="0" * 64, size=10)
        with pytest.raises(UpdateError) as refused:
            download_update(manifest, tmp_path / "updates")
        assert "مرفوض" in refused.value.message, url
        with pytest.raises(UpdateError):
            checked_url(url)
    assert not (tmp_path / "updates").exists()

    assert checked_url("https://updates.example.invalid/a.zip").startswith("https://")
    assert checked_url("http://127.0.0.1:8080/a.zip").startswith("http://")
    with pytest.raises(UpdateError):
        checked_url("http://updates.example.invalid/a.zip")


def test_the_vendor_key_generator_mints_a_licence_the_product_accepts(tmp_path: Path) -> None:
    tool = ROOT / "packaging" / "tools" / "vendor_keygen.py"
    keys = tmp_path / "keys"
    licence = tmp_path / "licence.json"
    key_out = tmp_path / "licence.key"

    def run(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed arguments, the interpreter running the tests
            [sys.executable, str(tool), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )

    made = run("init", "--key-id", "OMNI-VENDOR", "--out", str(keys))
    assert made.returncode == 0, made.stderr
    private, measured = owner_only(keys / "OMNI-VENDOR.private.pem")
    assert private, f"the private key is readable by more than its owner: {measured}"

    minted = run(
        "mint",
        "--key-id",
        "OMNI-VENDOR",
        "--private-key",
        str(keys / "OMNI-VENDOR.private.pem"),
        "--holder",
        "شركة النيل للمقاولات",
        "--edition",
        "professional",
        "--issued",
        "2026-12-01",
        "--expires",
        "2027-12-01",
        "--out",
        str(licence),
        "--key-out",
        str(key_out),
    )
    assert minted.returncode == 0, minted.stderr

    trusted = TrustedKeys.from_directory(keys)
    check = read_licence_file(licence, trusted, now=date(2026, 12, 9))
    assert check.state.value == "valid"
    assert check.claims is not None
    assert check.claims.holder == "شركة النيل للمقاولات"
    assert "ocr" in {feature.value for feature in check.features}

    installed = activate_from_key(
        key_out.read_text(encoding="utf-8").strip(),
        tmp_path / "state",
        trusted,
        today=date(2026, 12, 9),
    )
    assert installed.status.state == "valid"

    checked = run("verify", "--licence", str(licence), "--keys", str(keys))
    assert checked.returncode == 0, checked.stderr
    assert "professional" in checked.stdout

    tampered = tmp_path / "tampered.json"
    tampered.write_text(
        licence.read_text(encoding="utf-8").replace("شركة النيل للمقاولات", "شركة تانية"),
        encoding="utf-8",
    )
    refused = run("verify", "--licence", str(tampered), "--keys", str(keys))
    assert refused.returncode == 1


def test_a_leaf_layer_refuses_by_itself_when_no_checker_is_registered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The plugin loader is a leaf: it must fail closed even if the gate was never installed."""
    from omni.core import licence as core_licence  # noqa: PLC0415 - the hook, not the gate

    monkeypatch.setenv("OMNI_LICENCE_MODE", "production")
    core_licence.register(None)
    try:
        with pytest.raises(core_licence.FeatureRefusedError):
            scan(tmp_path)
    finally:
        core_licence.register(require)

    monkeypatch.setenv("OMNI_LICENCE_MODE", "development")
    core_licence.register(None)
    try:
        assert scan(tmp_path).plugins == ()
    finally:
        core_licence.register(require)


def test_the_streaming_export_the_grid_button_calls_is_gated_too(
    machine: SimpleNamespace, tmp_path: Path
) -> None:
    """ui/grid.py exports through reporting.xlsx_stream: the ribbon must hit the same gate."""
    with pytest.raises(FeatureBlockedError):
        export_query(None, "select 1", tmp_path / "grid.xlsx")
    with pytest.raises(FeatureBlockedError):
        export_rows(None, "orders", tmp_path / "rows.xlsx")
    assert not (tmp_path / "grid.xlsx").exists()

    activate(machine)
    try:
        export_query(None, "select 1", tmp_path / "grid.xlsx")
    except FeatureBlockedError:  # pragma: no cover - the gate must be open here
        pytest.fail("the licence grants export but the gate refused the grid path")
    except Exception:  # noqa: S110 - any other failure proves the gate let the call through
        pass


# --- the build switch -------------------------------------------------------
# The gates are a build-time choice, not a fact about the program: the build the
# office runs carries none of them. These tests are the evidence for that, and
# they run the same code as the ones above with the switch off.


@pytest.fixture
def office_build(monkeypatch: pytest.MonkeyPatch) -> None:
    """The build Mohamed runs: no commercial flag, so no gate at all."""
    monkeypatch.delenv("OMNI_COMMERCIAL", raising=False)
    monkeypatch.delenv("OMNI_LICENCE_MODE", raising=False)
    monkeypatch.delenv("OMNI_PRODUCTION", raising=False)


@pytest.mark.usefixtures("office_build", "machine")
def test_the_office_build_asks_for_no_licence_and_opens_the_paid_surfaces(
    tmp_path: Path,
) -> None:
    assert commercial_build() is False
    assert production_mode() is False
    assert refusal("ocr") is None
    assert allows("ocr") is True
    assert allows("plugins") is True
    assert allows("schedule") is True
    # The three surfaces the office uses every day, through the same call the
    # program makes: no licence on the machine, and none of them asks.
    require("ocr")
    require("report")
    require("batch")
    assert to_xlsx(_report(), tmp_path / "office.xlsx").is_file()


@pytest.mark.usefixtures("office_build")
def test_an_expired_licence_does_not_close_the_office_build(
    machine: SimpleNamespace,
) -> None:
    install_expired(machine)
    assert allows("ocr") is True
    assert allows("report") is True
    assert to_xlsx(_report(), machine.root / "expired.xlsx").is_file()


@pytest.mark.usefixtures("machine")
def test_the_switch_is_what_closes_the_gate(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Same empty machine, same code: only the flag differs."""
    monkeypatch.delenv("OMNI_COMMERCIAL", raising=False)
    for feature in ("ocr", "report", "batch"):
        assert allows(feature) is True
    monkeypatch.setenv("OMNI_COMMERCIAL", "1")
    for feature in ("ocr", "report", "batch"):
        assert allows(feature) is False
        with pytest.raises(FeatureBlockedError):
            require(feature)


@pytest.mark.usefixtures("machine")
def test_a_shipped_copy_reads_the_baked_flag_not_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An installed copy must not be able to open itself by setting a variable."""
    import sys  # noqa: PLC0415 - only this test changes how a build sees itself
    import types  # noqa: PLC0415 - a stand-in for the module the build bakes in

    flags = types.ModuleType("omni_build_flags")
    flags.COMMERCIAL = False
    monkeypatch.setitem(sys.modules, "omni_build_flags", flags)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    monkeypatch.setenv("OMNI_COMMERCIAL", "1")
    assert commercial_build() is False
    assert allows("ocr") is True

    flags.COMMERCIAL = True
    monkeypatch.setenv("OMNI_COMMERCIAL", "0")
    assert commercial_build() is True
    assert allows("ocr") is False


@pytest.mark.usefixtures("machine")
def test_a_shipped_copy_ignores_every_variable_that_loosens_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """النسخة المثبتة ما تفتحش بالمتغيرات: guards.py:8-10 وعدت بكده.

    `production_mode` كانت بتقرا `OMNI_LICENCE_MODE=development/off` و
    `OMNI_ALLOW_UNLICENSED=1` في بناء مجمّد كمان، فأي حد على الجهاز يقدر يفتح
    كل المدفوع. التست بيثبت إن البناء المجمّد بيقفل دايمًا.
    """
    import types  # noqa: PLC0415 - a stand-in for the module the build bakes in

    flags = types.ModuleType("omni_build_flags")
    flags.COMMERCIAL = True
    monkeypatch.setitem(sys.modules, "omni_build_flags", flags)
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    from omni.core.licence import production_mode  # noqa: PLC0415 - reads the patched state

    for variable, value in (
        ("OMNI_LICENCE_MODE", "development"),
        ("OMNI_LICENCE_MODE", "off"),
        ("OMNI_ALLOW_UNLICENSED", "1"),
    ):
        monkeypatch.setenv(variable, value)
        assert production_mode() is True, f"{variable}={value} opened a shipped build"


def test_a_build_without_a_key_says_so_on_the_version_line(capsys) -> None:
    """نسخة بلا مفتاح ثقة بتقولها في `--version`، مش في لوج البناء بس.

    المفتاح مدخل من المالك. البناء بيكمّل بتحذير (قرار محمد: رفض البناء بيمنع
    أي نسخة توصله)، بس اللي بيشتري لازم يشوف إن الطابعة التجارية مش متفعلة.
    """
    version()

    printed = capsys.readouterr().out
    if trusted_key_count() == 0:
        assert "نسخة بلا مفتاح ثقة" in printed, printed
    else:
        assert "نسخة بلا مفتاح ثقة" not in printed, printed
