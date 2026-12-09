"""The licence is enforced, not only displayed.

An expired licence shows a red badge *and* closes the guarded entry points: the
report builder and the service endpoints raise the licence's own refusal. The
window test builds the real window through ``build_window`` and reads the badge
out of its status bar.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest

from omni import desktop
from omni.commercial import active
from omni.commercial.activation import resolve_status, start_trial, today_local
from omni.commercial.licence_ui import LicenceBadge
from omni.commercial.state import STATE_ENV
from omni.licensing import Feature, FeatureNotLicensedError
from omni.reporting.engine import build
from omni.service.auth import TokenStore
from omni.service.server import Service


@pytest.fixture(autouse=True)
def _clean_gate(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # Everything here is about the gates, so the run is the commercial build.
    monkeypatch.setenv("OMNI_COMMERCIAL", "1")
    active.install(None)
    yield
    active.install(None)


def _expired(root: Path) -> None:
    start_trial(root, today=today_local() - timedelta(days=4000))
    assert resolve_status(root).state == "expired"


def test_build_window_shows_the_licence_badge_in_the_status_bar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real window carries the badge, and ``--check`` reports the licence state."""
    monkeypatch.setenv(STATE_ENV, str(tmp_path))
    _app, window, facts = desktop.build_window(["--check"])
    badges = window.statusBar().findChildren(LicenceBadge)
    assert len(badges) == 1
    assert facts["licence"] == "missing"
    assert badges[0].status.state == "missing"
    window.close()


def test_an_expired_licence_closes_report_building(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With the expired window installed, the report builder refuses in Arabic."""
    monkeypatch.setenv(STATE_ENV, str(tmp_path))
    _expired(tmp_path)
    _app, window, facts = desktop.build_window(["--check"])
    assert facts["licence"] == "expired"
    with pytest.raises(FeatureNotLicensedError) as refusal:
        build("تقرير", "Report", profession="accountant", sections=[], sources={})
    assert refusal.value.feature.value == "report"
    window.close()


def test_an_expired_licence_closes_the_service_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Profile, preview and chart all refuse once the installed status is expired."""
    monkeypatch.setenv(STATE_ENV, str(tmp_path))
    _expired(tmp_path)
    _app, window, _facts = desktop.build_window(["--check"])
    service = Service(TokenStore(), tmp_path)
    for call in (service.profile, service.preview, service.chart):
        with pytest.raises(FeatureNotLicensedError):
            call({"path": "x.csv"})
    window.close()


def test_without_an_installed_status_library_use_stays_open() -> None:
    """Scripts and tests that never built the window are not gated."""
    active.guard(Feature.REPORT)
    assert active.current() is None


def test_the_first_update_records_the_running_version_as_the_previous_one(tmp_path: Path) -> None:
    """No install record yet: the backup and the history name the real version."""
    from commercial_packaging_support import make_app_archive, manifest_for  # noqa: PLC0415
    from omni import __version__  # noqa: PLC0415
    from omni.commercial.state import UpdatePaths  # noqa: PLC0415
    from omni.commercial.updater import (  # noqa: PLC0415
        Downloaded,
        apply_staged,
        stage_update,
    )

    paths = UpdatePaths(tmp_path / "state").ensure()
    target = tmp_path / "install" / "OmniAnalyzer"
    target.mkdir(parents=True)
    (target / "OmniAnalyzer.exe").write_bytes(b"old")
    archive = make_app_archive(tmp_path / "u.zip", version="0.2.0")
    manifest = manifest_for(archive, version="0.2.0")
    staged = stage_update(
        Downloaded(path=archive, sha256=manifest.sha256, size=archive.stat().st_size),
        manifest,
        paths.staging,
    )
    record = apply_staged(staged, target, paths=paths)
    assert record.previous == __version__
    assert "unknown" not in str(record.backup)


def test_only_https_update_links_are_accepted() -> None:
    """A manifest pointing at plain http is refused as a manifest."""
    from omni.commercial.updates import _manifest_from_payload  # noqa: PLC0415

    payload = {
        "version": "0.2.0",
        "url": "http://example.invalid/a.zip",
        "sha256": "a" * 64,
        "size": 10,
    }
    assert isinstance(_manifest_from_payload(payload, "k"), str)
    payload["url"] = "https://example.invalid/a.zip"
    assert not isinstance(_manifest_from_payload(payload, "k"), str)


def test_keys_shipped_in_the_build_cannot_be_overridden_from_the_state_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When the build carries a key, the state folder and the environment are ignored."""
    from omni.commercial import activation  # noqa: PLC0415
    from omni.licensing import generate_keypair  # noqa: PLC0415

    _private, public = generate_keypair()
    built = tmp_path / "built"
    built.mkdir()
    (built / "vendor.pub").write_bytes(public)
    other = tmp_path / "state" / "keys"
    other.mkdir(parents=True)
    monkeypatch.setattr(activation, "BUILTIN_KEYS", built)
    monkeypatch.setenv(activation.KEYS_ENV, str(other))
    assert activation.load_trusted_keys(tmp_path / "state").key_ids() == ("vendor",)


def test_the_office_build_shows_no_badge_and_asks_for_no_licence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The build Mohamed runs: no switch, so no badge, and an expired file changes nothing."""
    monkeypatch.delenv("OMNI_COMMERCIAL", raising=False)
    monkeypatch.delenv("OMNI_LICENCE_MODE", raising=False)
    monkeypatch.setenv(STATE_ENV, str(tmp_path))
    _expired(tmp_path)
    _app, window, facts = desktop.build_window(["--check"])
    assert facts["commercial"] is False
    assert facts["licence"] == "open"
    assert window.statusBar().findChildren(LicenceBadge) == []
    # The expired file is on disk and the report builder still runs: an empty
    # report is refused for having no sections, not for a licence.
    try:
        build("تقرير", "Report", profession="accountant", sections=[], sources={})
    except FeatureNotLicensedError:  # pragma: no cover - the office build has no gate
        pytest.fail("the office build refused a report for a licence")
    except Exception:  # noqa: S110 - any other refusal proves the gate let the call through
        pass
    window.close()
