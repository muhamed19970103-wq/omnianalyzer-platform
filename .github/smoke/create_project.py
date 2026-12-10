"""Create a project in the real per-user folder and commit a table into it.

This is the app's own project code pointed at %LOCALAPPDATA%\\OmniAnalyzer\\projects,
the folder a user's "new project" button writes to. A pytest temp folder does not
show the WinError 5 that the built exe hit there, because the temp folder is
already writable by the same user in the same way the install folder is not.
"""

from __future__ import annotations

import os
from pathlib import Path

import pyarrow as pa

from omni.storage.project import Project

root = Path(os.environ["SMOKE_ROOT"])
name = os.environ.get("SMOKE_NAME", "smoke")
rows = int(os.environ.get("SMOKE_ROWS", "30"))

project = Project.create(root, name)
dataset = project.versions.create_dataset("sales")
table = pa.table(
    {
        "id": pa.array(range(rows), type=pa.int64()),
        "total": pa.array([i * 3 for i in range(rows)], type=pa.int64()),
    }
)
version = project.commit_table(dataset, table, operation_id="smoke-1")
# The dataset id is generated, not the name: hand it to the process that reopens
# the project instead of guessing it there.
id_file = os.environ.get("SMOKE_ID_FILE")
if id_file:
    Path(id_file).write_text(dataset, encoding="utf-8")
project.close()
print(f"created {root} version={version.version} rows={rows}")
