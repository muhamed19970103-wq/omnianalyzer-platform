# Phase 0.5: A1 and A2 local verification

## Baseline and scope

- Tested remote revision `c3b1954`: 1,081 tracked paths. Run 48587884002 on
  GitHub Actions Windows Server 2022: 5,435 passed, 59 skipped, 1 xfailed in the
  main suite; 56 passed in the separate UI job. No real Windows 10/11 result.
- Local work only: no push, hosted run, PR, release or tag update. No product
  code changed. Stop after A1 and A2 for approval.

## A1: Specification and evidence

`SPEC.md`, `AGENTS.md`, `CLAUDE.md`, the PR template, the ADR index and phase
report links record the rules and reporting shape. The Phase 14 link identifies
its existing checklist and the missing standalone completion report.
`tests/BASELINE.json`, `tests/baseline-windows-nodes.json` and
`scripts/check_baseline.py` preserve the historical evidence and detect removed
nodes, downgraded outcomes and changed golden files. The current golden set
contains chart and report assets; it is not the six Phase 13B UI screenshots.
The original specification sections and Addendum A were byte-compared with
source text. The baseline check accepted both original Windows job logs.

## A2: CI and the budget exception

- `pr-checks.yml`: Ubuntu/Python 3.12 lint, types, architecture, token and bounded
  test checks. The runner job is disabled unless `OMNI_ENABLE_FREE_PR_CHECKS`
  is explicitly enabled after the free allowance and hard cap are verified.
- `windows.yml`: preserves manual dispatch for the build and full suite. The
  Windows suite checks its baseline log; UI tests now fail the job if a file is
  missing, exits nonzero, or has no baseline evidence. Previously that UI step
  could exit zero even after a test file failed. The existing workflow-policy
  test retains its node name and now checks the exact, default-off PR exception.
- `verification.yml`: manual Ubuntu and Windows architecture, token, golden
  chart/report tests and Rust builds; opt-in bounded fuzz, a three-iteration
  smoke soak and a hosted-runner profile; manual Python dependency audit and
  CycloneDX inventory. This inventory describes the installed Python test
  environment, not the release installer. A release-grade SBOM is still open.
- `security.yml`: manual and default-off CodeQL and dependency-review entries;
  eligibility and execution on the private repo have not been verified.
  Dependabot pip/cargo configuration is staged, with version-update PRs off.
  Hosted secret scanning is not configured. No security feature is described
  as having run solely because YAML exists.
- GitHub Free billing was checked separately: included December compute and
  storage are exhausted and Actions shows an enforced zero-dollar budget.
  Scheduled nightlies and remote testing remain off.

## What actually ran locally

- `ruff check src tests scripts`: all checks passed.
- Selected architecture, token, golden, prompt, baseline and workflow-policy
  tests: 421 passed on Linux / Python 3.12.16 with Qt offscreen.
- `pytest --collect-only`: 5,555 items. This was collection, not a passing
  full suite; the Windows baseline is 5,551 across the two jobs.
- The full suite, mypy, Rust build, hosted workflows, installer tests on clean
  Windows 10/11, the PowerShell hardware script, hosted security entitlement
  and the new verification jobs were not run on this revision.

## Windows laptop verification (not run)

From the repo directory on the laptop, after Python 3.12 is installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,ui]'
.\.venv\Scripts\python.exe -m pytest -ra --junitxml=windows-desktop-tests.xml
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\record-reference-machine.ps1
```

This is the desktop test command, not a claim of a clean-machine install.
For the installer, on a clean Windows 10/11 machine, record Windows edition and
build with `winver`, then run the exact verified `OmniAnalyzer-Setup-0.1.5.exe`
and open OmniAnalyzer from Start. No results from that environment are on file.
Performance on the Windows laptop remains `not measured`; the hardware script
only records the machine. Historical Linux measurements are labeled separately
and no reference threshold is active.
