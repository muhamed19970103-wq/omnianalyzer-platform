"""Tests for the chart specification and its integrity rules."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from tests.factories import chart_spec

from omni.viz.models import (
    _REQUIRED_CHANNELS,
    Axis,
    AxisTruncation,
    Channel,
    DataRef,
    Downsampling,
    FieldRef,
    Integrity,
    MarkType,
    Scale,
    ScaleType,
    Transform,
    TransformType,
)


def test_valid_spec_hashes_stably() -> None:
    assert chart_spec().content_hash == chart_spec().content_hash


def test_missing_required_channel_is_rejected() -> None:
    with pytest.raises(ValidationError, match="requires channels"):
        chart_spec(encoding={Channel.X: FieldRef(field="month", dtype="text")}, axes=[])


def test_unknown_column_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown column"):
        chart_spec(
            encoding={
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="revenue", dtype="money"),
            },
            axes=[],
        )


def test_aggregation_must_be_declared() -> None:
    with pytest.raises(ValidationError, match=r"integrity\.aggregated is False"):
        chart_spec(
            encoding={
                Channel.X: FieldRef(field="month", dtype="text"),
                Channel.Y: FieldRef(field="total", dtype="money", aggregate="sum"),
            },
            axes=[],
        )


def test_declared_aggregation_requires_labels() -> None:
    with pytest.raises(ValidationError, match="aggregation_labels"):
        Integrity(aggregated=True)


def test_declared_aggregation_with_labels_is_accepted() -> None:
    spec = chart_spec(
        encoding={
            Channel.X: FieldRef(field="month", dtype="text"),
            Channel.Y: FieldRef(field="total", dtype="money", aggregate="sum"),
        },
        axes=[],
        integrity=Integrity(
            aggregated=True,
            aggregation_labels=["sum(total) by month"],
            plotted_row_count=12,
            source_row_count=5000,
        ),
    )
    assert spec.integrity.aggregated is True


def test_downsampling_must_be_declared() -> None:
    with pytest.raises(ValidationError, match=r"integrity\.downsampling is missing"):
        chart_spec(transforms=[Transform(type=TransformType.DOWNSAMPLE_LTTB)])


def test_downsampling_requires_plotted_count() -> None:
    with pytest.raises(ValidationError, match="plotted_row_count"):
        Integrity(downsampling=Downsampling(target_points=2000, source_points=1_000_000))


def test_log_scale_rejects_non_positive_domain() -> None:
    with pytest.raises(ValidationError, match="strictly positive"):
        Scale(channel=Channel.Y, type=ScaleType.LOG, domain=[0, 100])


def test_broken_axis_must_be_labelled() -> None:
    with pytest.raises(ValidationError, match="declared_in_label"):
        AxisTruncation(policy="explicit_break", break_reason="outlier at 10x")


def test_broken_axis_with_reason_and_label_is_accepted() -> None:
    truncation = AxisTruncation(
        policy="explicit_break", break_reason="one outlier at 10x", declared_in_label=True
    )
    axis = Axis(channel=Channel.Y, title_ar="الإجمالي", title_en="Total", truncation=truncation)
    assert axis.truncation.declared_in_label is True


def test_scale_for_unencoded_channel_is_rejected() -> None:
    with pytest.raises(ValidationError, match="not encoded"):
        chart_spec(scales=[Scale(channel=Channel.COLOR, type=ScaleType.ORDINAL)])


def test_plotted_cannot_exceed_source() -> None:
    with pytest.raises(ValidationError, match="cannot exceed"):
        Integrity(plotted_row_count=10, source_row_count=5)


def test_data_ref_requires_columns() -> None:
    with pytest.raises(ValidationError):
        DataRef(dataset_id="d", dataset_hash="0" * 64, row_count=0, columns=[])


def test_map_requires_geo_channel() -> None:
    with pytest.raises(ValidationError, match="requires channels"):
        chart_spec(mark=MarkType.MAP, axes=[])


def test_every_mark_has_a_channel_contract() -> None:
    assert set(_REQUIRED_CHANNELS) == set(MarkType)
