"""Notebook integration: the engine's answers as something a notebook can show.

Nothing in this package imports IPython or Jupyter. Every result is a plain
object with ``to_dict``, a readable ``str``, and an ``_repr_html_`` that a
notebook front end picks up when one is present. The same cell therefore runs
inside Jupyter, in a plain Python session, and in a test that has neither; see
docs/notebook-model.md.
"""

from omni.notebook.views import (
    BatchView,
    ChartView,
    ProfileView,
    batch_folder,
    chart_file,
    profile_file,
)

__all__ = [
    "BatchView",
    "ChartView",
    "ProfileView",
    "batch_folder",
    "chart_file",
    "profile_file",
]
