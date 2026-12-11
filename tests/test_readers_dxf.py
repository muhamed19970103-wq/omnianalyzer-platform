"""قارئ DXF: الرسم بيتقرا كأعداد وطبقات وأبعاد، والملف التالف بيرمي بكود.

الأرقام هنا متوقعة بالحرف: الرسم بيتولّد في التست بعدد كيانات معروف، فأي تغيير
في العدّ (أو في معنى عمود) بيكسّر التست. ده المقصود: الأرقام اللي بتطلع للمستخدم
لازم تكون هي الأرقام اللي في الرسم، مش أي رقم بيعدّي.
"""

from __future__ import annotations

from pathlib import Path

import ezdxf
import pytest

from omni.core.exceptions import OmniError
from omni.imports.service import ImportRequest, detect_kind, preview
from omni.readers.dxf import read_dxf

#: الأعداد اللي بيرسمها `_drawing` بالظبط، واللي المفروض تطلع من القارئ.
EXPECTED_COUNTS = {"LINE": 3, "LWPOLYLINE": 1, "CIRCLE": 1, "ARC": 1, "TEXT": 2, "DIMENSION": 1}
EXPECTED_LAYERS = {"WALLS": 5, "DOORS": 2, "TEXT": 2}


def _drawing(path: Path, *, with_block: bool = False) -> Path:
    """رسم بأعداد معروفة: ٣ خطوط، بولي لاين، دائرة، قوس، نصين، وبُعد واحد."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 4  # ملليمتر
    msp = doc.modelspace()
    for name in ("WALLS", "DOORS", "TEXT"):
        doc.layers.add(name)
    for index in range(3):
        msp.add_line((0, index), (10, index), dxfattribs={"layer": "WALLS"})
    msp.add_lwpolyline([(0, 0), (0, 10), (10, 10)], dxfattribs={"layer": "WALLS"})
    msp.add_circle((5, 5), radius=2, dxfattribs={"layer": "DOORS"})
    msp.add_arc((0, 0), radius=3, start_angle=0, end_angle=90, dxfattribs={"layer": "DOORS"})
    msp.add_text("مشروع فيلا النور", height=0.5, dxfattribs={"layer": "TEXT"})
    msp.add_text("لوحة رقم 1", height=0.5, dxfattribs={"layer": "TEXT"})
    dimension = msp.add_linear_dim(
        base=(0, -2), p1=(0, 0), p2=(10, 0), dxfattribs={"layer": "WALLS"}
    )
    dimension.render()
    if with_block:
        block = doc.blocks.new(name="DOOR_BLOCK")
        block.add_line((0, 0), (1, 0))
        block.add_circle((0.5, 0), radius=0.5)
        msp.add_blockref("DOOR_BLOCK", (20, 0), dxfattribs={"layer": "DOORS"})
    doc.saveas(path)
    return path


def test_the_counts_are_the_drawing_s_own_numbers(tmp_path: Path) -> None:
    """كل نوع كيان بعدده بالحرف، والإجمالي مجموعهم."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert dict(drawing.counts) == EXPECTED_COUNTS
    assert drawing.entities == sum(EXPECTED_COUNTS.values()) == 9


def test_every_layer_carries_its_own_count(tmp_path: Path) -> None:
    """الطبقات بعدد كياناتها — ده اللي بيتحوّل لجدول كميات."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert {layer.name: layer.entities for layer in drawing.layers} == EXPECTED_LAYERS
    assert sum(EXPECTED_LAYERS.values()) == drawing.entities


def test_the_quantity_rows_pair_a_layer_with_a_type(tmp_path: Path) -> None:
    """صف الكميات = (طبقة، نوع، عدد)، ومجموع الأعداد = إجمالي الكيانات."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert ("WALLS", "LINE", 3) in drawing.layer_types
    assert ("DOORS", "CIRCLE", 1) in drawing.layer_types
    assert sum(count for _layer, _kind, count in drawing.layer_types) == drawing.entities


def test_a_dimension_carries_the_measurement_not_a_placeholder(tmp_path: Path) -> None:
    """`<>` معناها «اكتب القياس»: المستخدم بيقرا ١٠، مش علامتين زاوية."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert len(drawing.dimensions) == 1
    assert drawing.dimensions[0].measurement == pytest.approx(10.0)
    assert drawing.dimensions[0].text == "10"
    assert drawing.dimensions[0].layer == "WALLS"


def test_the_texts_of_the_drawing_are_read(tmp_path: Path) -> None:
    """نصوص اللوحة (اسم المشروع، رقم اللوحة) بتوصل كما هي."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert drawing.texts == ("مشروع فيلا النور", "لوحة رقم 1")


def test_the_units_are_named_in_arabic(tmp_path: Path) -> None:
    """`$INSUNITS = 4` بيتكتب «ملليمتر»، مش رقم ٤."""
    drawing = read_dxf(_drawing(tmp_path / "plan.dxf"))
    assert drawing.units == "ملليمتر"
    assert drawing.version.startswith("AC")


def test_a_drawing_with_a_block_warns_that_its_inside_is_not_counted(tmp_path: Path) -> None:
    """البلوك بيتعدّ ككيان، واللي جواه مش محسوب — والتحذير في النتيجة نفسها."""
    drawing = read_dxf(_drawing(tmp_path / "block.dxf", with_block=True))
    assert dict(drawing.counts)["INSERT"] == 1
    assert any("INSERT" in warning and "بلوك" in warning for warning in drawing.warnings)


def test_a_dwg_is_refused_with_the_steps_to_convert_it(tmp_path: Path) -> None:
    """ملف DWG: رفض بكود، والرسالة بتقول خطوات التحويل بالعربي."""
    path = tmp_path / "plan.dwg"
    path.write_bytes(b"AC1032" + b"\x00" * 100)
    with pytest.raises(OmniError) as refused:
        read_dxf(path)
    assert refused.value.code == "OMNI-RDR-075"
    message = str(refused.value)
    assert "Save As" in message and "DXF" in message
    assert "Revit" in message


@pytest.mark.parametrize("damage", ["truncated", "random", "empty"])
def test_a_damaged_file_is_refused_not_half_read(tmp_path: Path, damage: str) -> None:
    """التالف بيرمي بكود — مفيش `Drawing` نصها صح ونصها غلط."""
    good = _drawing(tmp_path / "good.dxf").read_bytes()
    payloads = {
        "truncated": good[: len(good) // 2],
        "random": bytes(range(256)) * 8,
        "empty": b"",
    }
    path = tmp_path / f"{damage}.dxf"
    path.write_bytes(payloads[damage])
    with pytest.raises(OmniError) as refused:
        read_dxf(path)
    assert refused.value.code == "OMNI-RDR-075"


def test_a_drawing_with_nothing_in_it_is_a_refusal_not_an_empty_result(tmp_path: Path) -> None:
    """رسم مفيش فيه كيان: `OMNI-RDR-076`، مش نتيجة فاضية بتعدّي."""
    path = tmp_path / "blank.dxf"
    ezdxf.new("R2018").saveas(path)
    with pytest.raises(OmniError) as refused:
        read_dxf(path)
    assert refused.value.code == "OMNI-RDR-076"


def test_the_import_screen_sees_a_quantity_table(tmp_path: Path) -> None:
    """من الشاشة: النوع `dxf`، والأعمدة طبقة/نوع/عدد، والملاحظات فيها الوحدات."""
    path = _drawing(tmp_path / "plan.dxf")
    assert detect_kind(path) == "dxf"
    shown = preview(ImportRequest(path=path, table_name="dxf_plan"))
    assert shown.kind == "dxf"
    assert shown.columns == ("الطبقة", "النوع", "العدد")
    assert shown.row_count == len(EXPECTED_COUNTS)
    assert ("WALLS", "LINE", 3) in shown.rows
    assert any("ملليمتر" in note for note in shown.notes)
    assert any("بُعد" in note for note in shown.notes)


def test_the_reader_imports_without_a_home_directory(monkeypatch: pytest.MonkeyPatch) -> None:
    """طفل من غير مجلد home: ezdxf بيرمي عند الاستيراد على ويندوز، والقارئ بيفضل شغال.

    `ezdxf/_options.py` بيحل مجلد بياناته من `Path("~")` وقت الاستيراد، وطفل
    بيشتغل ببيئة منظّفة (حارس العزل اللي بيقرا ملفات عدائية) ماعندوش home على
    ويندوز، فبيرمي `RuntimeError: Could not determine home directory` ويموت قبل
    ما يقرا بايت. ده اللي خلّى ٧ تستات تفشل على ويندوز في الرن 48855195281.
    """
    import importlib
    from pathlib import Path

    from omni.readers import dxf

    real_expanduser = Path.expanduser

    def no_home(self: Path) -> Path:  # noqa: ARG001 - the signature Path.expanduser has
        raise RuntimeError("Could not determine home directory.")

    for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "HOME", "USERPROFILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(Path, "expanduser", no_home)
    try:
        reloaded = importlib.reload(dxf)
        assert callable(reloaded.readfile)
        assert reloaded.DXFStructureError is not None
    finally:
        monkeypatch.setattr(Path, "expanduser", real_expanduser)
        importlib.reload(dxf)
