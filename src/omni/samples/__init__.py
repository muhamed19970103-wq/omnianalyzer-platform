"""Sample projects: real-shaped data so the first screen is never empty.

Deterministic by construction: every table is generated from a fixed seed, so
a screenshot, a test and a user all see the same numbers.
"""

from omni.samples.demo import open_demo_project
from omni.samples.projects import (
    SampleProject,
    get_project,
    list_projects,
    materialise,
    payloads,
)

__all__ = [
    "SampleProject",
    "get_project",
    "list_projects",
    "materialise",
    "open_demo_project",
    "payloads",
]
