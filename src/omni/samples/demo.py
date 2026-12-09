"""Opening a sample project as a demonstration the screen can label.

The sample generator writes frames; :mod:`omni.commercial.demo` records that the
folder is a demonstration. This module is the one place that does both, so the
data and the marker can never be written apart.
"""

from __future__ import annotations

from pathlib import Path

from omni.commercial.demo import DemoSession, begin_session
from omni.samples.projects import get_project, materialise

__all__ = ["open_demo_project"]


def open_demo_project(base: Path | str, project_id: str) -> DemoSession:
    """Write one sample project under ``base`` and record it as a demonstration."""
    project = get_project(project_id)
    root = Path(base) / f"demo-{project.project_id}"
    written = materialise(project.project_id, root)
    return begin_session(
        root,
        project_id=project.project_id,
        project_name=project.name,
        files=[path.name for path in written.values()],
    )
