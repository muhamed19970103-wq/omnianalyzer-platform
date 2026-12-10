"""Open the project the previous process created, in a process of its own.

A project that only exists in the memory of the run that made it is not a
project: this reads the manifest, the catalogue and the stored table back off
the disk, and fails loudly if any of them is missing.
"""

from __future__ import annotations

import os
from pathlib import Path

from omni.storage.project import Project

root = Path(os.environ["SMOKE_ROOT"])
rows = int(os.environ.get("SMOKE_ROWS", "30"))

id_file = os.environ.get("SMOKE_ID_FILE")
dataset = Path(id_file).read_text(encoding="utf-8").strip() if id_file else "sales"
project = Project.open(root)
latest = project.versions.latest(dataset)
assert latest is not None, "the reopened project has no version for 'sales'"
assert latest.rows == rows, f"reopened rows {latest.rows} != {rows}"
assert project.versions.materialise(latest).num_rows == rows
info = project.info()
print(
    "reopened {name} rows={rows} datasets={datasets} objects={objects}".format(
        name=project.manifest["name"],
        rows=latest.rows,
        datasets=info["catalog"]["datasets"],
        objects=info["store"]["objects"],
    )
)
project.close()
