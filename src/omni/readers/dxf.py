"""DXF drawings: what the drawing is made of, in numbers the screen can show.

A drawing arrives as geometry, and an accountant cannot do anything with geometry.
What can be counted and read is: the layers and how many entities sit on each one,
the entity types (the quantities a bill of quantities is built from), the dimension
entities with the measurement each one carries, and the texts (title block, notes).

Nothing here renders, converts or writes a drawing, and nothing guesses a size from
geometry: a dimension is read from a ``DIMENSION`` entity, and a drawing with no
dimension entity reports no dimensions rather than a computed guess.

Scope, decided and not left open: DXF only. STEP and IGES are not read — there is no
``pythonocc-core`` wheel for Python 3.12, and building it per platform is out of
proportion to the need. ``.dwg`` is refused with the steps to turn it into a DXF,
because that is what the person holding the file has to do next. A damaged file is
refused loudly with ``OMNI-RDR-075``; an empty result is never returned in place of a
refusal.
"""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from omni.readers.ooxml import ReaderError


def _import_ezdxf() -> tuple[Any, Any, Any]:
    """The three names this reader needs from ezdxf, imported where the home may be missing.

    ezdxf resolves its data folder from the home directory while it imports, and
    ``Path("~").expanduser()`` raises ``RuntimeError: Could not determine home
    directory`` when there is none. A child process started with a stripped
    environment — the isolation harness that reads hostile files — has no home on
    Windows, so the reader died at import before it read a byte, and the DXF path
    looked dead on that platform. One temporary folder is enough for the import;
    nothing is written there unless the caller asks ezdxf to save something, which
    this reader never does.
    """
    try:
        return _ezdxf_names()
    except RuntimeError:
        fallback = tempfile.mkdtemp(prefix="omni-ezdxf-")
        for name in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "HOME", "USERPROFILE"):
            os.environ.setdefault(name, fallback)
        return _ezdxf_names()


def _ezdxf_names() -> tuple[Any, Any, Any]:
    """Import the reader's three names, raising whatever ezdxf raises."""
    from ezdxf.filemanagement import readfile  # noqa: PLC0415 - see _import_ezdxf
    from ezdxf.lldxf.const import DXFStructureError, DXFVersionError  # noqa: PLC0415

    return readfile, DXFStructureError, DXFVersionError


readfile, DXFStructureError, DXFVersionError = _import_ezdxf()

#: ``$INSUNITS`` values a drawing can carry, in the words the screen uses.
UNITS: dict[int, str] = {
    0: "بلا وحدة",
    1: "بوصة",
    2: "قدم",
    3: "ميل",
    4: "ملليمتر",
    5: "سنتيمتر",
    6: "متر",
    7: "كيلومتر",
    8: "ميكروبوصة",
    9: "ميل",
    10: "ياردة",
    11: "أنجستروم",
    12: "نانومتر",
    13: "ميكرومتر",
    14: "ديسيمتر",
    15: "ديكامتر",
    16: "هكتومتر",
    17: "جيجامتر",
    18: "وحدة فلكية",
    19: "سنة ضوئية",
    20: "فرسخ فلكي",
}

#: What the person holding a ``.dwg`` has to do, in the words they can act on.
DWG_STEPS = (
    "ملف DWG مش مدعوم، والبرنامج بيقرا DXF. حوّله من البرنامج اللي عندك: "
    "في AutoCAD: Save As ثم اختيار «DXF» (أو أمر SAVEAS وكتابة الامتداد .dxf)، "
    "وفي Revit: File ثم Export ثم CAD Formats ثم DXF. "
    "بعد التحويل ابعت الملف تاني وهو هيتقرا."
)


@dataclass(frozen=True, slots=True)
class LayerCount:
    """One layer of the drawing and how many entities sit on it."""

    name: str
    entities: int


@dataclass(frozen=True, slots=True)
class DimensionRead:
    """One dimension entity: the number it carries, its text, and its layer."""

    layer: str
    text: str
    measurement: float


@dataclass(frozen=True, slots=True)
class Drawing:
    """What a DXF file says, counted rather than drawn."""

    version: str
    units: str
    #: ``(min_x, min_y, max_x, max_y)`` from the header, or ``None`` when the file
    #: carries no extents. Read from the header, never computed from geometry.
    extents: tuple[float, float, float, float] | None
    layers: tuple[LayerCount, ...]
    #: Entity type → how many, biggest first.
    counts: tuple[tuple[str, int], ...]
    #: (layer, entity type, how many) — the rows of the quantity table, biggest first.
    layer_types: tuple[tuple[str, str, int], ...]
    dimensions: tuple[DimensionRead, ...]
    texts: tuple[str, ...]
    warnings: tuple[str, ...]

    @property
    def entities(self) -> int:
        """How many entities the model space holds."""
        return sum(count for _type, count in self.counts)

    @property
    def is_empty(self) -> bool:
        """True when the model space carries nothing to report."""
        return self.entities == 0


def _refuse(message: str, *, path: Path, reason: str, **extra: Any) -> ReaderError:
    """A refusal the caller can act on: a code, the path, and why."""
    return ReaderError(
        message,
        code="OMNI-RDR-075",
        context={"path": str(path), "reason": reason, **extra},
    )


def _units_name(doc: Any) -> str:
    """``$INSUNITS`` in words, and the raw number when it is one we do not know."""
    raw = doc.header.get("$INSUNITS", 0)
    try:
        number = int(raw)
    except (TypeError, ValueError):
        return f"وحدة غير معروفة ({raw!r})"
    return UNITS.get(number, f"وحدة غير معروفة ({number})")


def _extents(doc: Any) -> tuple[float, float, float, float] | None:
    """The header's extents, when the file carries both corners."""
    low = doc.header.get("$EXTMIN")
    high = doc.header.get("$EXTMAX")
    if low is None or high is None:
        return None
    try:
        extents = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
    except (TypeError, IndexError, ValueError):
        return None
    # الرسم الجديد بيبدأ بحدود مقلوبة (1e20 و-1e20). دي مش حدود، دي «مفيش».
    if extents[0] > extents[2] or extents[1] > extents[3]:
        return None
    return extents


def _text_of(entity: Any) -> str:
    """The words of a TEXT or MTEXT entity, without its formatting codes."""
    kind = entity.dxftype()
    if kind == "MTEXT":
        try:
            return str(entity.plain_text()).strip()
        except Exception:
            return str(entity.dxf.get("text", "")).strip()
    return str(entity.dxf.get("text", "")).strip()


def _number_text(value: float) -> str:
    """القياس كنص: 10 مش 10.0، و125.5 مش 125.50000000000001."""
    return f"{value:g}"


def _measurement_of(entity: Any) -> float | None:
    """The number a DIMENSION carries, or ``None`` when the entity cannot say it."""
    try:
        return float(entity.get_measurement())
    except Exception:
        return None


def _open(path: Path) -> Any:
    """Open the file, and turn every way it can be wrong into one coded refusal."""
    try:
        return readfile(str(path))
    except DXFStructureError as broken:
        raise _refuse(
            "ملف DXF تالف: البنية مش مكتملة، فالقراءة وقفت بدل ما ترجّع نص نتيجة.",
            path=path,
            reason="broken",
            detail=str(broken)[:200],
        ) from broken
    except DXFVersionError as version:
        raise _refuse(
            "إصدار الـDXF ده مش مدعوم.",
            path=path,
            reason="version",
            detail=str(version)[:200],
        ) from version
    except OSError as not_dxf:
        raise _refuse(
            "الملف مش DXF، أو مقصوص قبل نهايته.",
            path=path,
            reason="not-dxf",
            detail=str(not_dxf)[:200],
        ) from not_dxf


@dataclass(slots=True)
class _Tally:
    """What one pass over the model space found."""

    by_type: dict[str, int]
    by_layer: dict[str, int]
    by_layer_type: dict[tuple[str, str], int]
    dimensions: list[DimensionRead]
    texts: list[str]
    inserts: int


def _tally(modelspace: Any) -> _Tally:
    """Count the entities by type and by layer, and read the words and the sizes."""
    found = _Tally(by_type={}, by_layer={}, by_layer_type={}, dimensions=[], texts=[], inserts=0)
    for entity in modelspace:
        kind = entity.dxftype()
        found.by_type[kind] = found.by_type.get(kind, 0) + 1
        layer = str(entity.dxf.get("layer", "0"))
        found.by_layer[layer] = found.by_layer.get(layer, 0) + 1
        pair = (layer, kind)
        found.by_layer_type[pair] = found.by_layer_type.get(pair, 0) + 1
        if kind == "INSERT":
            found.inserts += 1
        elif kind == "DIMENSION":
            measurement = _measurement_of(entity)
            if measurement is not None:
                found.dimensions.append(_dimension(entity, layer, measurement))
        elif kind in {"TEXT", "MTEXT"}:
            words = _text_of(entity)
            if words:
                found.texts.append(words)
    return found


def _dimension(entity: Any, layer: str, measurement: float) -> DimensionRead:
    """One dimension entity as the screen shows it: the number, its text, its layer."""
    # «<>» في DXF معناها «اكتب القياس»، مش نص المستخدم.
    text = str(entity.dxf.get("text", "")).strip()
    if text in {"", "<>"}:
        text = _number_text(measurement)
    return DimensionRead(layer=layer, text=text, measurement=measurement)


def read_dxf(path: Path) -> Drawing:
    """Read one DXF file into the counts the screen shows.

    Raises ``ReaderError`` with ``OMNI-RDR-075`` when the file is not a DXF or is
    damaged, and ``OMNI-RDR-076`` when it opens but carries nothing to report.
    """
    path = Path(path)
    if path.suffix.lower() == ".dwg":
        raise _refuse(DWG_STEPS, path=path, reason="dwg")

    doc = _open(path)
    found = _tally(doc.modelspace())
    if not found.by_type:
        raise ReaderError(
            "الرسم اتقرا بس مفيش أي كيان في المساحة النموذجية، فمفيش حاجة تتقرا.",
            code="OMNI-RDR-076",
            context={"path": str(path), "version": doc.dxfversion},
        )

    warnings: list[str] = []
    if found.inserts:
        warnings.append(
            f"الرسم فيه {found.inserts} بلوك (INSERT). الكيانات اللي جوه البلوكات مش "
            "محسوبة في الأرقام دي، فالأعداد هنا أقل من اللي في الرسم."
        )

    return Drawing(
        version=str(doc.dxfversion),
        units=_units_name(doc),
        extents=_extents(doc),
        layers=tuple(
            LayerCount(name=name, entities=count)
            for name, count in sorted(found.by_layer.items(), key=lambda item: (-item[1], item[0]))
        ),
        counts=tuple(sorted(found.by_type.items(), key=lambda item: (-item[1], item[0]))),
        layer_types=tuple(
            (layer, kind, count)
            for (layer, kind), count in sorted(
                found.by_layer_type.items(), key=lambda item: (-item[1], item[0])
            )
        ),
        dimensions=tuple(found.dimensions),
        texts=tuple(found.texts),
        warnings=tuple(warnings),
    )
