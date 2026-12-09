"""A download is finished only when its bytes match the signed digest.

The server here is real: it runs on a loopback port, it honours ``Range`` unless a
test asks it not to, and it records the header of every request. That is what
makes "the download resumed" a fact a test can assert instead of a claim.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from commercial_packaging_support import make_app_archive, manifest_for, serve
from omni.commercial.state import UpdatePaths
from omni.commercial.updater import (
    UpdateError,
    UpdateIntegrityError,
    download_update,
    file_sha256,
)


def _paths(tmp_path: Path) -> UpdatePaths:
    return UpdatePaths(tmp_path / "state").ensure()


def test_a_download_matches_the_signed_digest(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    seen: list[tuple[int, int]] = []
    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        downloaded = download_update(
            manifest,
            _paths(tmp_path).downloads,
            progress=lambda done, total: seen.append((done, total)),
        )

    assert downloaded.size == len(body)
    assert downloaded.sha256 == manifest.sha256
    assert file_sha256(downloaded.path) == manifest.sha256
    assert downloaded.path.read_bytes() == body
    assert not downloaded.path.with_name(downloaded.path.name + ".part").exists()
    assert seen[-1] == (len(body), len(body))


def test_an_interrupted_download_resumes_from_its_part_file(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)
    part = paths.downloads / "OmniAnalyzer-0.2.0.zip.part"
    part.write_bytes(body[:100])

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        downloaded = download_update(manifest, paths.downloads)
        requests = list(server.requests)

    assert requests == ["OmniAnalyzer-0.2.0.zip|bytes=100-"]
    assert downloaded.path.read_bytes() == body
    assert downloaded.sha256 == manifest.sha256


def test_a_server_that_ignores_the_range_starts_the_file_again(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)
    (paths.downloads / "OmniAnalyzer-0.2.0.zip.part").write_bytes(body[:100])

    with serve({"OmniAnalyzer-0.2.0.zip": body}, support_range=False) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        downloaded = download_update(manifest, paths.downloads)

    assert downloaded.path.read_bytes() == body
    assert len(body) == downloaded.size


def test_a_part_file_bigger_than_the_release_is_thrown_away(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)
    (paths.downloads / "OmniAnalyzer-0.2.0.zip.part").write_bytes(b"x" * (len(body) + 50))

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        downloaded = download_update(manifest, paths.downloads)
        requests = list(server.requests)

    assert requests == ["OmniAnalyzer-0.2.0.zip|"]
    assert downloaded.path.read_bytes() == body


def test_a_digest_mismatch_deletes_what_was_downloaded(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        wrong = dataclasses.replace(manifest, sha256="0" * 64)
        with pytest.raises(UpdateIntegrityError) as caught:
            download_update(wrong, paths.downloads)

    assert "بصمة" in str(caught.value)
    assert caught.value.code == "OMNI-UPD-004"
    assert list(paths.downloads.iterdir()) == []


def test_a_short_download_is_refused_and_kept_for_a_resume(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)

    with serve({"OmniAnalyzer-0.2.0.zip": body}, truncate_to=10) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        with pytest.raises(UpdateIntegrityError) as caught:
            download_update(manifest, paths.downloads)

    assert "ناقص" in str(caught.value)
    part = paths.downloads / "OmniAnalyzer-0.2.0.zip.part"
    assert part.exists()
    assert part.stat().st_size == 10


def test_resume_false_starts_from_zero(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    body = archive.read_bytes()
    paths = _paths(tmp_path)
    (paths.downloads / "OmniAnalyzer-0.2.0.zip.part").write_bytes(body[:100])

    with serve({"OmniAnalyzer-0.2.0.zip": body}) as server:
        manifest = manifest_for(archive, url=server.url(archive.name))
        downloaded = download_update(manifest, paths.downloads, resume=False)
        requests = list(server.requests)

    assert requests == ["OmniAnalyzer-0.2.0.zip|"]
    assert downloaded.path.read_bytes() == body


def test_a_missing_file_on_the_server_is_reported_in_words(tmp_path: Path) -> None:
    archive = make_app_archive(tmp_path / "OmniAnalyzer-0.2.0.zip")
    paths = _paths(tmp_path)
    with serve({}) as server:
        manifest = manifest_for(archive, url=server.url("not-there.zip"))
        with pytest.raises(UpdateError) as caught:
            download_update(manifest, paths.downloads)
    assert caught.value.code == "OMNI-UPD-003"
    assert "404" in str(caught.value)
    assert list(paths.downloads.iterdir()) == []
