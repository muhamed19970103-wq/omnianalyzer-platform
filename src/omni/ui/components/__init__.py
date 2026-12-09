"""The component library: every screen is built from these parts.

Each component reads its colours, type and spacing from ``omni.ui.tokens``
and paints itself through the object names the stylesheet knows, so a new
theme needs no component change. The design-system parts (the indicator strip,
the data grid, the status badge and the filter band) read the merged design's
own token file through :mod:`omni.ui.components.design` for the same reason.
"""

from omni.ui.components.alerts import Alert
from omni.ui.components.badges import Badge
from omni.ui.components.buttons import Button
from omni.ui.components.cards import Card
from omni.ui.components.data_table import Column, DataTable, TableModel
from omni.ui.components.fields import Field, SelectField, Switch
from omni.ui.components.filter_bar import Chip, FilterChip, FilterChipBar
from omni.ui.components.gallery import StyleGallery
from omni.ui.components.kpi import Kpi, KpiCard, KpiStrip, Sparkline
from omni.ui.components.states import EmptyState, Skeleton
from omni.ui.components.status import StatusBadge
from omni.ui.components.table import NumericDelegate

__all__ = [
    "Alert",
    "Badge",
    "Button",
    "Card",
    "Chip",
    "Column",
    "DataTable",
    "EmptyState",
    "Field",
    "FilterChip",
    "FilterChipBar",
    "Kpi",
    "KpiCard",
    "KpiStrip",
    "NumericDelegate",
    "SelectField",
    "Skeleton",
    "Sparkline",
    "StatusBadge",
    "StyleGallery",
    "Switch",
    "TableModel",
]
