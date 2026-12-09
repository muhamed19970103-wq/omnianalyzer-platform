"""Streaming ingestion: bounded memory, real batches, honest failures."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pyarrow import ipc

from omni.ingest.streaming import StreamError, file_sha256, stream_text_to_arrow
from omni.storage.budget import MemoryBudget


def _budget(tmp_path: Path, limit: int = 8 * 1024 * 1024) -> MemoryBudget:
    return MemoryBudget(limit_bytes=limit, spill_dir=tmp_path / "spill")


def test_small_csv_streams_into_arrow(tmp_path: Path) -> None:
    source = tmp_path / "small.csv"
    source.write_text(
        "city,price,when\nCairo,12.50,2026-01-02\nGiza,7.25,2026-01-03\n", encoding="utf-8"
    )
    target = tmp_path / "small.arrow"
    result = stream_text_to_arrow(source, target, budget=_budget(tmp_path), batch_rows=1)
    assert result.rows == 2
    assert result.columns == 3
    assert result.delimiter == ","
    assert result.encoding.startswith("utf")
    assert result.output_bytes == target.stat().st_size
    with target.open("rb") as handle:
        table = ipc.open_stream(handle).read_all()
    assert table.num_rows == 2
    assert table.column_names == ["city", "price", "when"]
    assert [profile.kind.value for profile in result.profiles][0] == "text"


def test_semicolon_file_keeps_its_delimiter(tmp_path: Path) -> None:
    source = tmp_path / "euro.csv"
    source.write_text("item;price\nbread;1.234,56\nmilk;7,25\n", encoding="utf-8")
    result = stream_text_to_arrow(source, tmp_path / "euro.arrow", budget=_budget(tmp_path))
    assert result.delimiter == ";"
    assert result.columns == 2


def test_tight_budget_spills_instead_of_holding(tmp_path: Path) -> None:
    source = tmp_path / "wide.csv"
    rows = ["a,b,c"] + [f"{index},{index * 2},{index * 3}" for index in range(400)]
    source.write_text("\n".join(rows) + "\n", encoding="utf-8")
    result = stream_text_to_arrow(
        source,
        tmp_path / "wide.arrow",
        budget=_budget(tmp_path, limit=512),
        batch_rows=50,
    )
    assert result.rows == 400
    assert result.spills >= 1
    assert result.peak_accounted_bytes <= 512


def test_empty_file_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "empty.csv"
    source.write_text("", encoding="utf-8")
    with pytest.raises(StreamError) as caught:
        stream_text_to_arrow(source, tmp_path / "empty.arrow", budget=_budget(tmp_path))
    assert caught.value.code == "OMNI-ING-051"


def test_header_only_file_is_reported(tmp_path: Path) -> None:
    source = tmp_path / "header.csv"
    source.write_text("a,b\n", encoding="utf-8")
    with pytest.raises(StreamError) as caught:
        stream_text_to_arrow(source, tmp_path / "header.arrow", budget=_budget(tmp_path))
    assert caught.value.code == "OMNI-ING-052"


def test_arabic_bytes_are_detected_while_streaming(tmp_path: Path) -> None:
    source = tmp_path / "arabic.csv"
    source.write_bytes("المدينة,السعر\nالقاهرة,12.5\n".encode("cp1256"))
    result = stream_text_to_arrow(source, tmp_path / "arabic.arrow", budget=_budget(tmp_path))
    assert result.rows == 1
    assert result.encoding.lower().replace("-", "").replace("_", "") in {"cp1256", "windows1256"}


def test_file_sha256_matches_hashlib(tmp_path: Path) -> None:
    source = tmp_path / "hash.bin"
    payload = b"omnianalyzer" * 1000
    source.write_bytes(payload)
    assert file_sha256(source) == hashlib.sha256(payload).hexdigest()
