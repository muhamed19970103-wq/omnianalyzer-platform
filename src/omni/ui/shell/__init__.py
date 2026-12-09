"""The application shell: home, palette, search, breadcrumbs, jobs, notices.

Everything here is built from ``omni.ui.components`` and reads its colours
from the tokens, so the shell follows the theme like any other screen. The
shell attaches to a window it is given; it never builds one itself.
"""

from omni.ui.shell.breadcrumbs import Breadcrumbs
from omni.ui.shell.controller import Shell
from omni.ui.shell.home import HomeScreen
from omni.ui.shell.jobs_center import JobCenter
from omni.ui.shell.notifications import Notice, NotificationCenter
from omni.ui.shell.palette import CommandPalette
from omni.ui.shell.search import GlobalSearch
from omni.ui.shell.trust import ConfidenceBadge, KindPill, ProvenancePopover, TrustLegend

__all__ = [
    "Breadcrumbs",
    "CommandPalette",
    "ConfidenceBadge",
    "GlobalSearch",
    "HomeScreen",
    "JobCenter",
    "KindPill",
    "Notice",
    "NotificationCenter",
    "ProvenancePopover",
    "Shell",
    "TrustLegend",
]
