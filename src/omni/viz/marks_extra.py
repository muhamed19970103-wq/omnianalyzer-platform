"""The eight marks the first renderer left out, drawn for real.

Each function draws one mark type and returns what the renderer needs for its
integrity line and its provenance boxes: how many marks it drew, the values it
plotted, and the category each value belongs to. Nothing here is a sketch of a
chart. A treemap is laid out with the squarified algorithm, a sunburst walks the
hierarchy its rows describe, a sankey sizes its ribbons from the flows, a network
runs a fixed number of force iterations from a deterministic start, a map projects
real coordinates, and a calendar heatmap puts each date on its weekday.

The channels are the ones the spec declares for each mark in
``omni.viz.models._REQUIRED_CHANNELS``; a function reads those channels and no
others, so a spec that validates always has the columns its renderer needs.

Two rules hold for all of them:

* Colours come from the caller. ``colours`` is what the renderer resolved from the
  design tokens or the declared palette; no function here invents a colour.
* Every number plotted comes from the rows. A mark that cannot be placed raises
  :class:`omni.viz.render.RenderError` naming the field it was missing, rather
  than drawing an empty frame and calling it done.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from matplotlib.colors import to_rgba
from matplotlib.patches import Rectangle, Wedge

from omni.format.numbers import number_text
from omni.viz.models import Channel, ChartSpec, MarkType
from omni.viz.palettes import sequential
from omni.viz.render import RenderError
from omni.viz.shaping import arabic_month, shape

#: How many force iterations a network layout runs. Fixed so the same rows always
#: produce the same picture; a layout that depends on the clock is not evidence.
NETWORK_ITERATIONS = 120

#: The matplotlib Axes and the pandas frame arrive from the renderer, whose types
#: move between releases; both are kept loose here.
Axes = Any
Frame = Any

#: The separator an edge column uses for "source to target", written with
#: the rightwards arrow. Kept as an escape so the glyph lives in one place.
EDGE_SEPARATOR = "\u2192"

#: A treemap cell shorter than this share of the frame's height is left
#: unlabelled: the text would be clipped and a clipped word reads as a
#: different category. Width is checked against the text itself, not guessed.
TREEMAP_MIN_LABEL_HEIGHT = 0.06

#: Text ink and guide lines per background. These are the same values the
#: renderer paints its own text with, so a mark never looks foreign on the page.
LIGHT_INK = "#1A1A1A"
DARK_INK = "#E8EAED"
LIGHT_RULE = "#B0B0B0"
DARK_RULE = "#5A6672"

#: Extents below this are treated as flat: dividing by them would blow a layout
#: with no spread on one axis up to infinity.
FLAT_EXTENT = 1e-9

#: A background darker than this reads as a dark page, so labels need light ink.
DARK_BACKGROUND_LUMINANCE = 0.5

#: Where a radar's series names sit, in axes fractions: a column at the top left,
#: with a colour swatch beside each name.
RADAR_LEGEND_X = 0.02
RADAR_LEGEND_TOP = 0.97
RADAR_LEGEND_STEP = 0.055
RADAR_SWATCH = 0.035

#: A sunburst wedge narrower than this many degrees is left unlabelled.
SUNBURST_MIN_LABEL_DEGREES = 18.0
#: Points for a name outside the ring, and the least vertical room between
#: two names on the same side.
SUNBURST_LABEL_POINTS = 7.5
SUNBURST_LABEL_GAP = 0.24

#: How much room a map leaves around its points, as a share of their span, and
#: the least padding in degrees so a single point still has a frame.
MAP_VIEW_PADDING = 0.25
MAP_MIN_PADDING = 2.0

#: How many graticule lines a map aims for, and the degree steps it may use.
MAP_GRATICULE_TARGET = 8
MAP_GRATICULE_STEPS = (1.0, 2.0, 5.0, 10.0, 15.0, 30.0, 45.0, 90.0)

#: The valid range of a geographic coordinate, in degrees.
LATITUDE_LIMIT = 90
LONGITUDE_LIMIT = 180

#: The radius the network layout is scaled to, and the frame it is drawn in. The
#: gap between them leaves room for the node labels.
#: The drawing area the force layout works in, the pull toward the centre, and
#: the radius the finished layout is scaled to.
NETWORK_AREA = 4.0
NETWORK_GRAVITY = 0.02
NETWORK_FIT_RADIUS = 0.95
NETWORK_FRAME = 1.35

#: How far a flat layout may be stretched on its short axis to fill the frame.
NETWORK_MAX_STRETCH = 3.0

#: A radar with fewer axes than this cannot show a shape, so it is refused and
#: the caller is told to draw a bar chart instead.
RADAR_MIN_AXES = 3


def _field(spec: ChartSpec, channel: Channel, *, mark: MarkType) -> str:
    """The column a mark needs, or a refusal that names what was missing."""
    reference = spec.encoding.get(channel)
    if reference is None:
        raise RenderError(
            f"mark {mark.value!r} needs an encoding on channel {channel.value!r} and has none"
        )
    return reference.field


def _measure(spec: ChartSpec, mark: MarkType) -> str:
    """The measure column: the size channel, or y when the spec puts it there."""
    if Channel.SIZE in spec.encoding:
        return spec.encoding[Channel.SIZE].field
    return _field(spec, Channel.Y, mark=mark)


def _numeric(frame: Frame, field: str, *, mark: MarkType) -> np.ndarray:
    """One column as floats, refused by name when it is not numeric."""
    try:
        return np.asarray(frame[field].to_numpy(dtype=float), dtype=float)
    except (TypeError, ValueError) as error:
        raise RenderError(
            f"mark {mark.value!r} needs a numeric column on {field!r}: {error}"
        ) from error


def _texts(frame: Frame, field: str) -> list[str]:
    """One column as text."""
    return [str(value) for value in frame[field].tolist()]


def _ink_for(axes: Axes) -> str:
    """The label ink for the figure's own background.

    The renderer sets the figure face from the design tokens, so reading it here
    keeps a label legible in dark mode instead of painting near-black on
    near-black.
    """
    red, green, blue, _alpha = to_rgba(axes.figure.get_facecolor())
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    return DARK_INK if luminance < DARK_BACKGROUND_LUMINANCE else LIGHT_INK


def _rule_for(axes: Axes) -> str:
    """The colour of a spoke or guide line on this background."""
    red, green, blue, _alpha = to_rgba(axes.figure.get_facecolor())
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    return DARK_RULE if luminance < DARK_BACKGROUND_LUMINANCE else LIGHT_RULE


def _label(axes: Axes, x: float, y: float, text: str, *, size: float = 8.5) -> None:
    """Place a short label, shaped for Arabic when it is Arabic."""
    axes.text(x, y, shape(text), ha="center", va="center", fontsize=size, color=_ink_for(axes))


def _text_fits(axes: Axes, text: str, size: float, width_fraction: float) -> bool:
    """Whether ``text`` fits across a cell that is ``width_fraction`` of the axes.

    A cell's label is dropped when it would spill over its neighbour and read as
    belonging to the next rectangle. The check is the width in points the cell
    offers against the width the characters need at that size.
    """
    box = axes.get_window_extent()
    available = width_fraction * box.width * 72.0 / axes.figure.dpi
    needed = max(len(text), 1) * size * 0.62
    return bool(available >= needed)


def _squarify(
    values: np.ndarray, width: float, height: float
) -> list[tuple[float, float, float, float]]:
    """Squarified treemap layout: rectangles whose aspect ratios stay near one."""
    rectangles: list[tuple[float, float, float, float]] = []
    total = float(values.sum()) or 1.0
    areas = [float(value) * width * height / total for value in values]
    x0, y0, w, h = 0.0, 0.0, width, height
    index = 0
    while index < len(areas):
        horizontal = w >= h
        span = h if horizontal else w
        row: list[float] = []
        best = math.inf
        while index + len(row) < len(areas):
            candidate = [*row, areas[index + len(row)]]
            side = sum(candidate) / span if span else 0.0
            worst = max(
                (max(side / (area / side), (area / side) / side) for area in candidate if area > 0),
                default=math.inf,
            )
            if worst > best and row:
                break
            best = worst
            row = candidate
        side = sum(row) / span if span else 0.0
        offset = y0 if horizontal else x0
        for area in row:
            cell = area / side if side else 0.0
            if horizontal:
                rectangles.append((x0, offset, side, cell))
            else:
                rectangles.append((offset, y0, cell, side))
            offset += cell
        if horizontal:
            x0 += side
            w -= side
        else:
            y0 += side
            h -= side
        index += len(row)
    return rectangles


#: تحت النسبة دي الخلية بتتكتب «<1%» بدل ما تتقرّب لصفر.
SMALLEST_VISIBLE_SHARE = 0.01


def _share_text(share: float) -> str:
    """A cell's share of the whole, never «0%» for a cell that holds something.

    A treemap cell labelled «0%» is a cell with money in it that reads as nothing.
    Under one percent the label says «<1%» instead. On an Arabic chart the number
    and the percent sign are Arabic too: «٣٣٪» on a page whose axis says «٢٠٠,٠٠٠».
    """
    if 0 < share < SMALLEST_VISIBLE_SHARE:
        return "<" + number_text(1, "percent", places=0)
    return number_text(share * 100, "percent", places=0)


def draw_treemap(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """A squarified treemap: the measure is the area, not the length of a bar."""
    label_field = _field(spec, Channel.COLOR, mark=MarkType.TREEMAP)
    value_field = _measure(spec, MarkType.TREEMAP)
    labels = _texts(frame, label_field)
    values = _numeric(frame, value_field, mark=MarkType.TREEMAP)
    if len(values) == 0:
        raise RenderError("a treemap needs at least one row")
    if (values < 0).any():
        raise RenderError("a treemap needs non-negative values; a negative area has no meaning")

    order = np.argsort(-values)
    ordered_values = values[order]
    ordered_labels = [labels[int(index)] for index in order]
    axes.set_xlim(0, 1)
    axes.set_ylim(0, 1)
    axes.axis("off")
    total = float(ordered_values.sum()) or 1.0
    for position, (x, y, w, h) in enumerate(_squarify(ordered_values, 1.0, 1.0)):
        axes.add_patch(
            Rectangle(
                (x, y),
                w,
                h,
                facecolor=colours[position % len(colours)],
                edgecolor=_ink_for(axes),
                linewidth=0.8,
            )
        )
        share = float(ordered_values[position]) / total
        share_text = _share_text(share)
        name = ordered_labels[position]
        if h > TREEMAP_MIN_LABEL_HEIGHT and _text_fits(axes, name, 8.5, w):
            _label(axes, x + w / 2, y + h / 2, f"{name}\n{share_text}")
        elif h > TREEMAP_MIN_LABEL_HEIGHT and _text_fits(axes, share_text, 7.0, w):
            # Too narrow for the name, but still a cell a reader will point at:
            # the share alone keeps it from being an anonymous rectangle.
            _label(axes, x + w / 2, y + h / 2, share_text, size=7.0)
    return len(ordered_values), [float(value) for value in ordered_values], ordered_labels


def draw_sunburst(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """A radial hierarchy: one ring per level, each wedge its share of its parent.

    The hierarchy comes from the colour column as ``parent/child/grandchild``.
    """
    path_field = _field(spec, Channel.COLOR, mark=MarkType.SUNBURST)
    value_field = _measure(spec, MarkType.SUNBURST)
    paths = [
        tuple(part.strip() for part in path.split("/") if part.strip())
        for path in _texts(frame, path_field)
    ]
    values = _numeric(frame, value_field, mark=MarkType.SUNBURST)
    if len(values) == 0 or any(not path for path in paths):
        raise RenderError("a sunburst needs a non-empty hierarchy path on every row")

    totals: dict[tuple[str, ...], float] = {}
    for path, value in zip(paths, values, strict=True):
        for depth in range(1, len(path) + 1):
            key = path[:depth]
            totals[key] = totals.get(key, 0.0) + float(value)
    root_total = float(values.sum()) or 1.0
    depth_count = max(len(path) for path in paths)

    # الفرع كله بلون واحد: الابن بيورث لون أبوه، والفرعين المختلفين بلونين.
    # قبل كده اللون كان بيتبع العمق، فالقرص كله كان بيطلع حلقتين بلونين مسطحين
    # والقارئ مش شايف غير قرص واحد من غير تقسيم.
    roots = sorted({path[0] for path in paths})
    branch_colour = {name: colours[index % len(colours)] for index, name in enumerate(roots)}
    # The names sit outside the ring with a leader line: an Arabic label inside a
    # thin wedge runs over its neighbours, and a rotated one is hard to read.
    axes.set_xlim(-1.95, 1.95)
    axes.set_ylim(-1.45, 1.45)
    axes.set_aspect("equal")
    axes.axis("off")
    drawn = 0
    plotted: list[float] = []
    labels: list[str] = []
    outside: list[tuple[float, float, str]] = []
    for depth in range(1, depth_count + 1):
        start_angle = 90.0
        for path in sorted({path[:depth] for path in paths if len(path) >= depth}):
            total = totals[path]
            span = total / root_total * 360.0
            axes.add_patch(
                Wedge(
                    (0.0, 0.0),
                    depth / depth_count,
                    theta1=start_angle - span,
                    theta2=start_angle,
                    width=1.0 / depth_count,
                    facecolor=branch_colour[path[0]],
                    edgecolor=_ink_for(axes),
                    linewidth=0.5,
                )
            )
            if span > SUNBURST_MIN_LABEL_DEGREES:
                middle = math.radians(start_angle - span / 2)
                outside.append((math.cos(middle), math.sin(middle), path[-1]))
            drawn += 1
            plotted.append(total)
            labels.append("/".join(path))
            start_angle -= span
    _sunburst_outside_labels(axes, outside)
    return drawn, plotted, labels


def _sunburst_outside_labels(axes: Axes, entries: list[tuple[float, float, str]]) -> None:
    """Name each wedge outside the ring, pushing the names apart so none collide."""
    if not entries:
        return
    placed: list[tuple[float, float, float, float, str]] = []
    for cosine, sine, text in entries:
        side = 1.0 if cosine >= 0.0 else -1.0
        placed.append((side, cosine, sine, sine * 1.18, text))
    # Names on the same side are laid out top to bottom and pushed apart: a row
    # that ends up at its neighbour's height would put two leader lines on top
    # of each other and the reader could not tell which wedge is which.
    for side in (-1.0, 1.0):
        column = sorted(
            (item for item in placed if item[0] == side), key=lambda item: item[3], reverse=True
        )
        for index in range(1, len(column)):
            previous = column[index - 1]
            side_of, cosine, sine, y, text = column[index]
            if previous[3] - y < SUNBURST_LABEL_GAP:
                y = previous[3] - SUNBURST_LABEL_GAP
            column[index] = (side_of, cosine, sine, y, text)
        placed = [item for item in placed if item[0] != side] + column
    for side, cosine, sine, y, text in placed:
        axes.plot(
            [cosine, side * 1.10, side * 1.15],
            [sine, y, y],
            color=_rule_for(axes),
            linewidth=0.5,
            solid_capstyle="butt",
        )
        axes.text(
            side * 1.18,
            y,
            shape(text),
            ha="left" if side > 0 else "right",
            va="center",
            fontsize=SUNBURST_LABEL_POINTS,
            color=_ink_for(axes),
        )


def _edges(
    frame: Frame, spec: ChartSpec, mark: MarkType
) -> tuple[list[str], list[str], np.ndarray]:
    """The source, target and weight of every edge a flow or graph mark draws.

    The detail column carries the edge as ``source`` then the separator then
    ``target``; when it carries only
    the source, the colour column is the target. Either way the weight is the
    measure column, and a row that cannot name both ends is refused.
    """
    detail_field = _field(spec, Channel.DETAIL, mark=mark)
    details = _texts(frame, detail_field)
    colour_ref = spec.encoding.get(Channel.COLOR)
    sources: list[str] = []
    targets: list[str] = []
    for detail in details:
        if EDGE_SEPARATOR in detail:
            source, _, target = detail.partition(EDGE_SEPARATOR)
            sources.append(source.strip())
            targets.append(target.strip())
        elif colour_ref is not None:
            sources.append(detail)
        else:
            raise RenderError(
                f"mark {mark.value!r} needs each edge as 'source{EDGE_SEPARATOR}target' "
                f"on {detail_field!r}, or a colour column to name the target"
            )
    if colour_ref is not None:
        from_colour = _texts(frame, colour_ref.field)
        if not targets:
            targets = from_colour
        elif any(left != right for left, right in zip(targets, from_colour, strict=True)):
            raise RenderError(
                f"mark {mark.value!r} names two different targets: the edge text on "
                f"{detail_field!r} and the colour column {colour_ref.field!r}"
            )
    if any(not source or not target for source, target in zip(sources, targets, strict=True)):
        raise RenderError(f"mark {mark.value!r} needs a non-empty source and target on every row")
    weights = _numeric(frame, _measure(spec, mark), mark=mark)
    if (weights < 0).any():
        raise RenderError(f"mark {mark.value!r} needs non-negative weights")
    return sources, targets, weights


def draw_sankey(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """A flow diagram: sources left, targets right, ribbon width is the flow."""
    sources, targets, flows = _edges(frame, spec, MarkType.SANKEY)
    if not sources:
        raise RenderError("a sankey needs at least one edge")
    left = sorted(set(sources))
    right = sorted(set(targets))
    grand = float(flows.sum()) or 1.0

    left_totals = {
        name: float(flows[[i for i, s in enumerate(sources) if s == name]].sum()) for name in left
    }
    right_totals = {
        name: float(flows[[i for i, t in enumerate(targets) if t == name]].sum()) for name in right
    }

    axes.set_xlim(0, 1)
    axes.set_ylim(0, 1)
    axes.axis("off")

    def stack(names: list[str], totals: dict[str, float]) -> dict[str, tuple[float, float]]:
        placed: dict[str, tuple[float, float]] = {}
        cursor = 1.0
        gap = 0.02 * len(names)
        for name in names:
            height = totals[name] / grand * (1.0 - gap)
            placed[name] = (cursor - height, cursor)
            cursor -= height + 0.02
        return placed

    left_span = stack(left, left_totals)
    right_span = stack(right, right_totals)
    for name, (low, high) in left_span.items():
        axes.add_patch(
            Rectangle(
                (0.0, low),
                0.03,
                high - low,
                facecolor=colours[0],
                edgecolor=_ink_for(axes),
                linewidth=0.5,
            )
        )
        axes.text(
            0.04,
            (low + high) / 2,
            shape(name),
            ha="left",
            va="center",
            fontsize=8.5,
            color=_ink_for(axes),
        )
    for name, (low, high) in right_span.items():
        axes.add_patch(
            Rectangle(
                (0.97, low),
                0.03,
                high - low,
                facecolor=colours[1 % len(colours)],
                edgecolor=_ink_for(axes),
                linewidth=0.5,
            )
        )
        axes.text(
            0.96,
            (low + high) / 2,
            shape(name),
            ha="right",
            va="center",
            fontsize=8.5,
            color=_ink_for(axes),
        )

    left_cursor = {name: left_span[name][1] for name in left}
    right_cursor = {name: right_span[name][1] for name in right}
    for source, target, flow in zip(sources, targets, flows, strict=True):
        thickness = float(flow) / grand
        y0_top = left_cursor[source]
        y0_bottom = y0_top - thickness
        left_cursor[source] = y0_bottom
        y1_top = right_cursor[target]
        y1_bottom = y1_top - thickness
        right_cursor[target] = y1_bottom
        grid = np.linspace(0.0, 1.0, 40)
        curve = 0.5 - 0.5 * np.cos(np.pi * grid)
        axes.fill_between(
            0.03 + grid * 0.94,
            y0_bottom + (y1_bottom - y0_bottom) * curve,
            y0_top + (y1_top - y0_top) * curve,
            color=colours[2 % len(colours)],
            alpha=0.55,
            linewidth=0,
        )
    return (
        len(flows),
        [float(value) for value in flows],
        [
            f"{source}{EDGE_SEPARATOR}{target}"
            for source, target in zip(sources, targets, strict=True)
        ],
    )


def network_layout(sources: list[str], targets: list[str], weights: Any) -> dict[str, np.ndarray]:
    """Force-directed positions for a weighted graph, one per node.

    A fixed number of Fruchterman-Reingold iterations run from a deterministic
    starting ring: repulsion between every pair, attraction along every edge, and
    a weak pull to the centre so a leaf cannot drift out of the frame. Attraction
    grows with the square of the distance, so a connected group settles close
    together and the picture shows clusters rather than an even ring.
    """
    nodes = sorted({*sources, *targets})
    if not nodes:
        raise RenderError("a network needs at least one node")
    count = len(nodes)
    position = {
        name: np.array([math.cos(2 * math.pi * i / count), math.sin(2 * math.pi * i / count)])
        for i, name in enumerate(nodes)
    }
    index = {name: i for i, name in enumerate(nodes)}
    edges = [
        (index[source], index[target], float(weight))
        for source, target, weight in zip(sources, targets, weights, strict=True)
    ]
    ideal = math.sqrt(NETWORK_AREA / count)
    for step in range(NETWORK_ITERATIONS):
        temperature = 0.1 * (1.0 - step / NETWORK_ITERATIONS) + 0.001
        displacement = np.zeros((count, 2))
        for first in range(count):
            for second in range(first + 1, count):
                delta = position[nodes[first]] - position[nodes[second]]
                distance = float(np.linalg.norm(delta)) or 1e-6
                # Repulsion keeps every pair apart; attraction below pulls the
                # pairs that share an edge back together, so a connected group
                # reads as a cluster instead of a ring.
                force = ideal * ideal / distance
                displacement[first] += delta / distance * force
                displacement[second] -= delta / distance * force
        heaviest = max((weight for _, _, weight in edges), default=1.0) or 1.0
        for left_index, right_index, weight in edges:
            delta = position[nodes[left_index]] - position[nodes[right_index]]
            distance = float(np.linalg.norm(delta)) or 1e-6
            force = distance * distance / ideal * (1.0 + weight / heaviest)
            displacement[left_index] -= delta / distance * force
            displacement[right_index] += delta / distance * force
        for position_index in range(count):
            # A weak pull to the centre: a node with no edges otherwise drifts
            # away for ever and leaves the frame.
            displacement[position_index] -= position[nodes[position_index]] * NETWORK_GRAVITY
        for position_index, name in enumerate(nodes):
            step_vector = displacement[position_index]
            length = float(np.linalg.norm(step_vector)) or 1e-6
            position[name] = position[name] + step_vector / length * min(length, temperature)

    # The force pass has no fixed frame, so the drawing is centred on its own
    # centroid and scaled to fit. Without this a leaf node drifts off the canvas
    # and the picture silently loses a node that the numbers still count.
    coords = np.asarray([position[name] for name in nodes], dtype=float)
    coords = coords - coords.mean(axis=0)
    extent = np.abs(coords).max(axis=0)
    extent = np.where(extent < FLAT_EXTENT, 1.0, extent)
    widest = float(extent.max())
    # Each axis is scaled to fill the frame, capped at NETWORK_MAX_STRETCH times
    # the uniform scale: a chain-like graph is nearly flat, and beyond that cap
    # the extra height would be numeric noise rather than structure.
    scale = np.minimum(
        NETWORK_FIT_RADIUS / extent,
        NETWORK_MAX_STRETCH * NETWORK_FIT_RADIUS / widest,
    )
    coords = coords * scale
    return {name: coords[index] for index, name in enumerate(nodes)}


def draw_network(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """Draw a weighted graph: a node per endpoint, an edge per flow."""
    sources, targets, weights = _edges(frame, spec, MarkType.NETWORK)
    position = network_layout(sources, targets, weights)
    nodes = sorted(position)
    edges = [
        (nodes.index(source), nodes.index(target), float(weight))
        for source, target, weight in zip(sources, targets, weights, strict=True)
    ]

    axes.axis("off")
    axes.set_xlim(-NETWORK_FRAME, NETWORK_FRAME)
    axes.set_ylim(-NETWORK_FRAME, NETWORK_FRAME)
    largest = float(weights.max()) if weights.size else 1.0
    for left_index, right_index, weight in edges:
        first, second = position[nodes[left_index]], position[nodes[right_index]]
        axes.plot(
            [first[0], second[0]],
            [first[1], second[1]],
            color=colours[1 % len(colours)],
            linewidth=0.6 + 2.4 * weight / (largest or 1.0),
            alpha=0.7,
        )
    degree = dict.fromkeys(nodes, 0.0)
    for left_index, right_index, weight in edges:
        degree[nodes[left_index]] += weight
        degree[nodes[right_index]] += weight
    top_degree = max(degree.values()) or 1.0
    for name in nodes:
        point = position[name]
        axes.scatter(
            [point[0]],
            [point[1]],
            s=40 + 240 * degree[name] / top_degree,
            color=colours[0],
            edgecolor=_ink_for(axes),
            linewidth=0.6,
            zorder=3,
        )
        _label(axes, point[0], point[1] - 0.12, name, size=8)
    return (
        len(edges),
        [float(value) for value in weights],
        [
            f"{source}{EDGE_SEPARATOR}{target}"
            for source, target in zip(sources, targets, strict=True)
        ],
    )


def _pad(coordinates: np.ndarray) -> float:
    """Room to leave around the plotted points on one axis, in degrees."""
    span = float(coordinates.max() - coordinates.min())
    return max(span * MAP_VIEW_PADDING, MAP_MIN_PADDING)


def _graticule_step(span: float) -> float:
    """The smallest degree step that keeps the graticule under its target count."""
    for step in MAP_GRATICULE_STEPS:
        if span / step <= MAP_GRATICULE_TARGET:
            return step
    return MAP_GRATICULE_STEPS[-1]


def _ticks_between(low: float, high: float, step: float) -> list[float]:
    """Graticule positions on ``step`` inside ``low``..``high``, endpoints included."""
    first = math.ceil(low / step) * step
    ticks: list[float] = []
    tick = first
    while tick <= high + step / 2:
        ticks.append(round(tick, 6))
        tick += step
    return ticks


def draw_map(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """Points at their real coordinates on an equirectangular projection.

    There is no basemap. The geometry a map needs is a licensed dataset this build
    does not ship, and a coastline drawn from memory would be a claim about the
    data that nobody verified. The projection, the graticule and the degree labels
    are real, and the caption says there is no basemap.
    """
    geo_field = _field(spec, Channel.GEO, mark=MarkType.MAP)
    pairs = [value.replace(" ", "").split(",") for value in _texts(frame, geo_field)]
    try:
        latitudes = np.asarray([float(pair[0]) for pair in pairs], dtype=float)
        longitudes = np.asarray([float(pair[1]) for pair in pairs], dtype=float)
    except (IndexError, ValueError) as error:
        raise RenderError(f"a map needs 'latitude,longitude' on {geo_field!r}: {error}") from error
    if latitudes.size == 0:
        raise RenderError("a map needs at least one coordinate pair")
    if (np.abs(latitudes) > LATITUDE_LIMIT).any() or (np.abs(longitudes) > LONGITUDE_LIMIT).any():
        raise RenderError("a map needs latitudes within 90 and longitudes within 180 degrees")

    # The view follows the points rather than the whole globe: six cities on a
    # world map are a smudge in one corner. The span is padded so even a single
    # point has a frame, and the graticule is stepped to that span.
    lat_low = max(float(latitudes.min()) - _pad(latitudes), -LATITUDE_LIMIT)
    lat_high = min(float(latitudes.max()) + _pad(latitudes), LATITUDE_LIMIT)
    lon_low = max(float(longitudes.min()) - _pad(longitudes), -LONGITUDE_LIMIT)
    lon_high = min(float(longitudes.max()) + _pad(longitudes), LONGITUDE_LIMIT)
    lat_step = _graticule_step(lat_high - lat_low)
    lon_step = _graticule_step(lon_high - lon_low)
    lat_ticks = _ticks_between(lat_low, lat_high, lat_step)
    lon_ticks = _ticks_between(lon_low, lon_high, lon_step)
    axes.set_xlim(lon_low, lon_high)
    axes.set_ylim(lat_low, lat_high)
    axes.set_xticks(lon_ticks)
    axes.set_yticks(lat_ticks)
    axes.set_xticklabels([f"{tick:.0f}°" for tick in lon_ticks], fontsize=8)
    axes.set_yticklabels([f"{tick:.0f}°" for tick in lat_ticks], fontsize=8)
    axes.grid(True, color=colours[1 % len(colours)], linewidth=0.4, alpha=0.5)
    axes.set_axisbelow(True)
    sizes = None
    if Channel.SIZE in spec.encoding:
        measured = _numeric(frame, spec.encoding[Channel.SIZE].field, mark=MarkType.MAP)
        top = float(measured.max()) or 1.0
        sizes = 30 + 220 * measured / top
    axes.scatter(
        longitudes,
        latitudes,
        s=sizes if sizes is not None else 40,
        color=colours[0],
        edgecolor=_ink_for(axes),
        linewidth=0.5,
        zorder=3,
    )
    return (
        len(latitudes),
        [float(value) for value in latitudes],
        [f"{lat:.4f},{lon:.4f}" for lat, lon in zip(latitudes, longitudes, strict=True)],
    )


def draw_radar(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """One closed polygon per series across the categories, on a shared radial scale."""
    axis_field = _field(spec, Channel.X, mark=MarkType.RADAR)
    value_field = _field(spec, Channel.Y, mark=MarkType.RADAR)
    categories = list(dict.fromkeys(_texts(frame, axis_field)))
    if len(categories) < RADAR_MIN_AXES:
        raise RenderError("a radar needs at least three axes; fewer is a bar chart")
    angles = np.linspace(0, 2 * math.pi, len(categories), endpoint=False).tolist()
    angles.append(angles[0])

    colour_ref = spec.encoding.get(Channel.COLOR)
    series: list[tuple[str, list[float]]] = []
    if colour_ref is not None:
        names = list(dict.fromkeys(_texts(frame, colour_ref.field)))
        for name in names:
            subset = frame[frame[colour_ref.field].astype(str) == name]
            lookup = dict(
                zip(
                    _texts(subset, axis_field),
                    _numeric(subset, value_field, mark=MarkType.RADAR).tolist(),
                    strict=True,
                )
            )
            series.append((name, [float(lookup.get(category, 0.0)) for category in categories]))
    else:
        lookup = dict(
            zip(
                _texts(frame, axis_field),
                _numeric(frame, value_field, mark=MarkType.RADAR).tolist(),
                strict=True,
            )
        )
        series.append(("", [float(lookup.get(category, 0.0)) for category in categories]))

    # Room for the category names: at ±1.3 the label of a full-length spoke sat
    # on the polygon edge and read as part of the line.
    axes.set_xlim(-1.42, 1.42)
    axes.set_ylim(-1.42, 1.42)
    axes.set_aspect("equal")
    axes.axis("off")
    peak = max((max(values) for _, values in series), default=1.0) or 1.0
    spokes = [
        math.radians(90.0 - 360.0 * index / len(categories)) for index in range(len(categories))
    ]
    for spoke, category in zip(spokes, categories, strict=True):
        axes.plot(
            [0.0, math.cos(spoke)], [0.0, math.sin(spoke)], color=_rule_for(axes), linewidth=0.6
        )
        _label(axes, 1.17 * math.cos(spoke), 1.17 * math.sin(spoke), category, size=8.5)
    for position, (name, values) in enumerate(series):
        colour = colours[position % len(colours)]
        points = [
            (value / peak * math.cos(spoke), value / peak * math.sin(spoke))
            for value, spoke in zip(values, spokes, strict=True)
        ]
        closed = [*points, points[0]]
        axes.plot(
            [point[0] for point in closed],
            [point[1] for point in closed],
            color=colour,
            linewidth=1.8,
        )
        axes.fill(
            [point[0] for point in closed],
            [point[1] for point in closed],
            color=colour,
            alpha=0.18,
        )
        if name:
            # Series names sit in a column at the top left, in axes coordinates so
            # the column stays put whatever the radial scale is. Below the plot
            # they land on the axis title, which reads as one long caption.
            row = RADAR_LEGEND_TOP - RADAR_LEGEND_STEP * position
            axes.plot(
                [RADAR_LEGEND_X, RADAR_LEGEND_X + RADAR_SWATCH],
                [row, row],
                transform=axes.transAxes,
                color=colour,
                linewidth=2.4,
                solid_capstyle="butt",
                clip_on=False,
            )
            axes.text(
                RADAR_LEGEND_X + RADAR_SWATCH + 0.02,
                row,
                shape(name),
                transform=axes.transAxes,
                ha="left",
                va="center",
                fontsize=8,
                color=_ink_for(axes),
            )
    return (
        len(series),
        [float(value) for _, values in series for value in values],
        list(categories),
    )


#: 1970-01-01, the day numpy counts from, was a Thursday: index 4 in a grid whose
#: first row is Sunday. Without this every date lands four rows from its weekday.
EPOCH_WEEKDAY_SUNDAY_FIRST = 4

#: Days in a week.
DAYS_IN_WEEK = 7


def calendar_cells(day_numbers: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Row and column of every date in a Sunday-first calendar grid.

    ``day_numbers`` are days since 1970-01-01. The row is the weekday and the
    column is the week, counted from the Sunday on or before the first date, so
    two dates in the same week share a column and a week never starts mid-row.
    """
    weekdays = (day_numbers + EPOCH_WEEKDAY_SUNDAY_FIRST) % DAYS_IN_WEEK
    first = int(day_numbers.min())
    first_sunday = first - (first + EPOCH_WEEKDAY_SUNDAY_FIRST) % DAYS_IN_WEEK
    weeks = (day_numbers - first_sunday) // DAYS_IN_WEEK
    return weekdays, weeks


def draw_calendar_heatmap(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """A date grid: one cell per day, weekday down the side, week along the top."""
    date_field = _field(spec, Channel.X, mark=MarkType.CALENDAR_HEATMAP)
    value_field = _field(spec, Channel.COLOR, mark=MarkType.CALENDAR_HEATMAP)
    try:
        dates = np.asarray([np.datetime64(value[:10]) for value in _texts(frame, date_field)])
    except ValueError as error:
        raise RenderError(f"a calendar heatmap needs dates on {date_field!r}: {error}") from error
    values = _numeric(frame, value_field, mark=MarkType.CALENDAR_HEATMAP)
    if len(dates) == 0:
        raise RenderError("a calendar heatmap needs at least one date")

    day_numbers = dates.astype("datetime64[D]").astype(int)
    weekdays, weeks = calendar_cells(day_numbers)
    top = float(values.max()) if values.size else 1.0

    axes.set_xlim(-0.5, float(weeks.max()) + 0.5)
    axes.set_ylim(-0.5, 6.5)
    axes.set_yticks(list(range(7)))
    axes.set_yticklabels(
        [
            shape(name)
            for name in ("الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت")
        ],
        fontsize=8,
    )
    axes.invert_yaxis()
    month_ticks: dict[int, str] = {}
    labelled: set[str] = set()
    for position, week in enumerate(weeks):
        shade = 1.0 - (float(values[position]) / (top or 1.0))
        axes.add_patch(
            Rectangle(
                (float(week) - 0.45, float(weekdays[position]) - 0.45),
                0.9,
                0.9,
                facecolor=sequential("blue", max(0.0, min(1.0, shade))),
                edgecolor=colours[0],
                linewidth=0.4,
            )
        )
        # One tick per month, at the first week that month appears in; a label on
        # every column repeats the same month nine times and says nothing.
        month = str(dates[position])[:7]
        if month not in labelled:
            labelled.add(month)
            month_ticks[int(week)] = month
    axes.set_xticks(sorted(month_ticks))
    axes.set_xticklabels(
        [arabic_month(month_ticks[week]) for week in sorted(month_ticks)], fontsize=8
    )
    axes.tick_params(axis="y", length=0)
    return len(values), [float(value) for value in values], [str(value)[:10] for value in dates]


def draw_bullet(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """Actual against target on one row per category, with the target as a tick."""
    value_field = _field(spec, Channel.Y, mark=MarkType.BULLET)
    # Category ticks are a comb of dashes beside each name; the names are enough.
    axes.tick_params(axis="y", length=0)
    actual = _numeric(frame, value_field, mark=MarkType.BULLET)
    if actual.size == 0:
        raise RenderError("a bullet chart needs at least one row")
    category_ref = spec.encoding.get(Channel.X)
    categories = (
        _texts(frame, category_ref.field) if category_ref is not None else [""] * len(actual)
    )
    target_ref = spec.encoding.get(Channel.COLOR)
    if target_ref is not None and target_ref.dtype in {"money", "int", "float", "number"}:
        targets = _numeric(frame, target_ref.field, mark=MarkType.BULLET)
    else:
        declared = next(
            (
                scale.domain[1]
                for scale in spec.scales
                if scale.channel == Channel.Y and scale.domain is not None
            ),
            None,
        )
        targets = np.full(
            len(actual), float(declared) if declared is not None else float(actual.max())
        )

    positions = np.arange(len(actual))
    ceiling = float(max(float(actual.max()), float(targets.max()))) or 1.0
    axes.set_xlim(0, ceiling * 1.05)
    axes.set_ylim(-0.6, len(actual) - 0.4)
    axes.set_yticks(positions)
    axes.set_yticklabels([shape(category) for category in categories], fontsize=9)
    for position, value in enumerate(actual):
        for band, alpha in ((1.0, 0.10), (0.75, 0.16), (0.5, 0.22)):
            axes.add_patch(
                Rectangle(
                    (0, position - 0.3),
                    ceiling * band,
                    0.6,
                    facecolor=colours[1 % len(colours)],
                    alpha=alpha,
                    linewidth=0,
                )
            )
        axes.add_patch(
            Rectangle(
                (0, position - 0.18),
                float(value),
                0.36,
                facecolor=colours[0],
                edgecolor=_ink_for(axes),
                linewidth=0.5,
            )
        )
        axes.vlines(
            float(targets[position]),
            position - 0.34,
            position + 0.34,
            color=_ink_for(axes),
            linewidth=2.0,
        )
    return len(actual), [float(value) for value in actual], categories


#: Keep the grid readable; larger grids need an explicit filter.
MAX_FACET_SIDE = 6
PANEL_GAP_SHARE = 0.28
MAX_FACET_CATEGORIES = 12


def draw_small_multiples(
    axes: Axes, frame: Frame, spec: ChartSpec, colours: tuple[str, ...] | list[str]
) -> tuple[int, list[float], list[str]]:
    """Draw one panel per facet, using the same category positions and scale."""
    mark = MarkType.SMALL_MULTIPLES
    row_keys = _texts(frame, _field(spec, Channel.ROW, mark=mark))
    column_keys = _texts(frame, _field(spec, Channel.COLUMN, mark=mark))
    categories = _texts(frame, _field(spec, Channel.X, mark=mark))
    values = _numeric(frame, _measure(spec, mark), mark=mark)
    if not len(values):
        raise RenderError("small multiples needs at least one row")
    if not np.isfinite(values).all():
        raise RenderError("small multiples needs finite values")

    row_values = list(dict.fromkeys(row_keys))
    column_values = list(dict.fromkeys(column_keys))
    if max(len(row_values), len(column_values)) > MAX_FACET_SIDE:
        raise RenderError(f"small multiples supports at most {MAX_FACET_SIDE} facets per side")
    labels = list(dict.fromkeys(categories))
    if len(labels) > MAX_FACET_CATEGORIES:
        raise RenderError(f"small multiples supports at most {MAX_FACET_CATEGORIES} x categories")
    positions = {label: index for index, label in enumerate(labels)}
    panels: dict[tuple[str, str], dict[str, float]] = {}
    for row, column, label, value in zip(row_keys, column_keys, categories, values, strict=True):
        panel_values = panels.setdefault((row, column), {})
        if label in panel_values:
            raise RenderError("small multiples needs unique x categories within each panel")
        panel_values[label] = float(value)

    low, high = min(0.0, float(values.min())), max(0.0, float(values.max()))
    margin = (high - low) * 0.08
    bottom, top = (low - margin if low < 0 else 0.0), (high + margin if high else 0.0)
    if low == high:
        top = 1.0
    rtl = spec.theme.direction == "rtl"
    ink, rule = _ink_for(axes), _rule_for(axes)
    axes.set_axis_off()
    width = 1.0 / (len(column_values) + (len(column_values) - 1) * PANEL_GAP_SHARE)
    height = 1.0 / (len(row_values) + (len(row_values) - 1) * PANEL_GAP_SHARE)
    drawn_values: list[float] = []
    drawn_labels: list[str] = []
    for row_index, row in enumerate(row_values):
        for column_index, column in enumerate(column_values):
            x = column_index * width * (1 + PANEL_GAP_SHARE)
            y = 1 - height - row_index * height * (1 + PANEL_GAP_SHARE)
            panel = axes.inset_axes([1 - x - width if rtl else x, y, width, height])
            entries = panels.get((row, column), {})
            _style_facet_panel(
                panel,
                axes,
                row,
                column,
                (bottom, top),
                positions,
                entries,
                colours[0],
                spec.theme.direction,
                ink,
                rule,
                bottom_row=row_index == len(row_values) - 1,
                reading_edge=column_index == 0,
            )
            drawn_labels.extend(entries)
            drawn_values.extend(entries.values())
    return len(drawn_values), drawn_values, drawn_labels


def _style_facet_panel(  # noqa: PLR0917 - panel geometry, data and style
    panel: Axes,
    axes: Axes,
    row: str,
    column: str,
    limits: tuple[float, float],
    positions: dict[str, int],
    entries: dict[str, float],
    colour: str,
    direction: str,
    ink: str,
    rule: str,
    *,
    bottom_row: bool,
    reading_edge: bool,
) -> None:
    """Set the shared axes and draw the data, or label the empty panel."""
    rtl = direction == "rtl"
    labels = list(positions)
    panel.set_facecolor(axes.get_facecolor())
    panel.set_title(shape(f"{row} · {column}", direction=direction), fontsize=8, color=ink, pad=3)
    panel.set_ylim(*limits)
    bounds = (-0.6, len(labels) - 0.4)
    panel.set_xlim(*(bounds[::-1] if rtl else bounds))
    panel.axhline(0, color=rule, linewidth=0.5)
    if entries:
        panel.bar(
            [positions[label] for label in entries],
            list(entries.values()),
            color=colour,
            linewidth=0,
            width=0.72,
        )
    else:
        empty = "لا توجد بيانات" if rtl else "No data"
        panel.text(
            0.5,
            0.5,
            shape(empty, direction=direction),
            transform=panel.transAxes,
            ha="center",
            va="center",
            fontsize=8,
            color=ink,
        )
    panel.set_xticks(range(len(labels)))
    panel.set_xticklabels([shape(label, direction=direction) for label in labels])
    if rtl:
        panel.yaxis.tick_right()
    panel.tick_params(axis="x", colors=ink, labelsize=7, length=0, pad=2, labelbottom=bottom_row)
    panel.tick_params(
        axis="y",
        colors=ink,
        labelsize=7,
        length=2 if reading_edge else 0,
        labelleft=not rtl and reading_edge,
        labelright=rtl and reading_edge,
    )
    for spine in panel.spines.values():
        spine.set_linewidth(0.5)
        spine.set_color(rule)
