"""Fail if the gate lists and the tree disagree about the UI test files.

The UI job runs a fixed list of test files, one process each, and the suite job
ignores that same list because those files run there instead. The two lists are
the only thing that decides which UI file runs where, so drift between them is
silent: a file can end up in neither and nothing runs it at all.

Three questions, each answered by name when it fails:

  1. do the two lists name the same files?
  2. does every name in them exist in the tree?
  3. does every tests/test_ui_*.py on disk sit in the UI job's list, or in
     ui_gate_suite_only.txt, the committed list of files deliberately left to
     the suite job?

The lists are read out of the workflow itself, so there is no third copy to
keep in step. A tree that adds a screen and its test has to put the file in the
UI job's list or in ui_gate_suite_only.txt, and that edit is the decision.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "windows.yml"
SUITE_ONLY = ROOT / "scripts" / "ui_gate_suite_only.txt"
UI_JOB_MARKER = "$files = @("
SUITE_IGNORE_MARKER = "$uiFiles = @("
NAME = re.compile(r'"(tests/[^"]+\.py)"')


def listed(text: str, marker: str) -> set[str] | None:
    """The quoted test paths inside the PowerShell array that starts at marker."""
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if marker in line:
            names: set[str] = set()
            for later in lines[index:]:
                names.update(NAME.findall(later))
                if later.strip() == ")":
                    return names
    return None


def main() -> int:
    text = WORKFLOW.read_text(encoding="utf-8")
    ui_job = listed(text, UI_JOB_MARKER)
    suite_ignored = listed(text, SUITE_IGNORE_MARKER)
    problems: list[str] = []
    if ui_job is None:
        problems.append(
            f"could not read the UI job's list ({UI_JOB_MARKER}) out of {WORKFLOW.name}"
        )
    if suite_ignored is None:
        problems.append(
            f"could not read the suite's ignore list ({SUITE_IGNORE_MARKER}) out of {WORKFLOW.name}"
        )
    if problems:
        return report(problems)

    for name in sorted(suite_ignored - ui_job):
        problems.append(
            f"{name}: the suite ignores it and the UI job does not run it, so nothing runs it"
        )
    for name in sorted(ui_job - suite_ignored):
        problems.append(
            f"{name}: the UI job runs it and the suite does not ignore it, so it runs twice"
        )
    for name in sorted(ui_job | suite_ignored):
        if not (ROOT / name).is_file():
            problems.append(f"{name}: named in a gate list but not in the tree")

    suite_only = {
        line.strip()
        for line in SUITE_ONLY.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    on_disk = {path.relative_to(ROOT).as_posix() for path in ROOT.glob("tests/test_ui_*.py")}
    for name in sorted(on_disk - ui_job - suite_only):
        problems.append(
            f"{name}: on disk but in neither the UI job's list nor ui_gate_suite_only.txt, "
            "so no gate was chosen for it"
        )
    for name in sorted(suite_only - on_disk):
        problems.append(f"{name}: in ui_gate_suite_only.txt but not in the tree")

    if problems:
        return report(problems)
    print(
        f"ui gate lists: ok - {len(ui_job)} files in the UI job, "
        f"{len(suite_only)} left to the suite, {len(on_disk)} tests/test_ui_*.py on disk"
    )
    return 0


def report(problems: list[str]) -> int:
    print(f"ui gate lists: FAILED - {len(problems)} problem(s)")
    for problem in problems:
        print(f"  {problem}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
