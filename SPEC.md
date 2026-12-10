# OmniAnalyzer specification

## Original requirements (verbatim)

QUALITY BAR
- Every feature must work on real-world hostile input. No placeholders, no mocked logic, no "simplified for brevity", no TODO stubs. If something is too large for one response, say so, split it into named sub-tasks, and deliver one completely.
- If a format detail, regulation, or algorithm is uncertain, state the uncertainty and the verification method instead of guessing. Never invent tax rules or accounting standards: rules are data-driven, versioned, sourced, and dated.
- Prefer the correct hard solution over the easy approximate one, and explain tradeoffs.

CORRECTNESS GUARANTEES (each enforced by automated tests)
1. Provenance: every extracted or computed value carries source file hash, sheet/cell or page/bbox, extraction method, transformation lineage, and confidence. Nothing is anonymous. Any number in a report or chart can be traced back to its source in one click.
2. Source immutability: source files are never modified. Verify by SHA-256 before/after.
3. Exact arithmetic: money, quantities, and tax use Decimal/fixed-point, never binary float. Rounding rules and currency precision are explicit and configurable per jurisdiction.
4. Locality: processing one region/column/table never alters anything else. Prove with hash-based tests.
5. Reconciliation: totals, subtotals, cross-foots, and control totals are recomputed and compared to the source. Every mismatch is reported, never silently fixed.
6. Reproducibility: every analysis is a replayable, versioned pipeline (operation log) with deterministic output and an immutable audit trail (who/what/when).
7. Honest uncertainty: OCR, ML, and heuristic outputs carry confidence; low-confidence values are flagged for human review, never silently accepted.
8. Separation of fact and judgment: the system reports findings and evidence; it never presents an ML score or a tax interpretation as a conclusion without showing the rule, the data, and the assumptions.

WORKFLOW
- Phased delivery. Never start a phase until I write "approved".
- For every phase, in order: (1) goals and non-goals, (2) risks and open questions, (3) detailed design with data structures and algorithms, (4) complete code, (5) tests and benchmarks, (6) verification checklist with measurable pass/fail criteria, (7) known limitations stated honestly, (8) dependencies for the next phase.
- Deliver file by file with full contents. Never abbreviate with "..." or "rest is similar".
- If my request conflicts with these rules, tell me and propose the best alternative.

## Addendum A (verbatim)

ADDENDUM A - PHASE 0.5: TRUST, VERIFICATION AND DELIVERY HARDENING
(Adds to every earlier rule and does not weaken or replace any of them. If anything here conflicts with a prior rule, tell me and propose the best alternative.)

CONTEXT
The project lives in a GitHub repository, and all testing and verification happen there. Reported state: Phases 0-13 and 13B are done, 384 files, 1570 tests. First action: verify these numbers yourself on the latest commit and record them.

STEP 1 (before touching anything): confirm your understanding in 5 lines, list the risks, and give a file-by-file change plan. Then stop and wait for my "go". Everything is additive. All 1570 existing tests must stay green after every step, and you report the counts.

A1) THE REPOSITORY IS THE SOURCE OF TRUTH
- Create SPEC.md at the repo root containing, verbatim, the QUALITY BAR, CORRECTNESS GUARANTEES, WORKFLOW, and this addendum. Add AGENTS.md (or whatever file your tooling reads) instructing every session to read SPEC.md first.
- Keep docs/adr/ for every architectural decision and docs/phase-N-report.md for every phase.
- Work on a branch per step with a pull request. No direct pushes to main. The PR template must include: goals and non-goals, test counts before/after, risks, and "not tested".
- Add tests/BASELINE.json holding the current test counts, golden-screenshot set, and benchmark numbers. CI fails if any count drops or any benchmark regresses beyond a declared threshold.

A2) CI ON GITHUB ACTIONS
- Matrix: ubuntu and windows, Python 3.12. Jobs: ruff, type checks, the full test suite, test_architecture, token lint, Hypothesis tests, offscreen golden screenshots, and the Rust build if present.
- Security: CodeQL (for supported languages), dependency-review, Dependabot (pip/cargo), pip-audit, secret scanning, and a CycloneDX SBOM published as an artifact on every release.
- Nightly jobs: parser fuzzing, a short soak test, and benchmarks stored as artifacts and compared against the baseline.
- Honesty requirement: the windows-latest runner is Windows Server, not Windows 10/11 desktop. Every report must say whether a result came from "CI runner" or "real Windows 10/11 machine"; otherwise mark it "not tested" and give me the exact commands to run on my own machine. Clean-machine installer tests must state which environment they ran on.

A3) REFERENCE MACHINE AND BENCHMARKS
- Every benchmark automatically records the hardware it ran on (CPU, core count, RAM, disk, OS) inside its own result file.
- Performance budgets in SPEC.md are defined against ONE reference machine that I will specify. If a budget exceeds what a hosted runner can do (for example 100M rows), use a larger or self-hosted runner if available; otherwise report "not measured" and never extrapolate from a smaller size.
- A number counts as a pass only if it was measured on the reference machine, or is clearly labeled with the machine it came from.

A4) TEST DATA
- corpus/ with a manifest entry per file: source, license, SHA-256, type (synthetic/real), and labels.
- Synthetic data comes from a seeded generator and is labeled synthetic. Report precision/recall separately for synthetic and real data; never merge them.
- Lock the train/dev/test split by hash. Never tune any logic on the test split.
- Real files I provide must never be committed to a public repository unless anonymized by a documented procedure; otherwise they go to a private repository or encrypted Git LFS. Document the anonymization procedure in docs.
- Reference outputs (Excel/LibreOffice recalculated values) are stored together with how they were generated and the tool versions used.

A5) JURISDICTION AND RULE PACKS
- Phase 9 (accounting and tax) starts only after I name the jurisdiction. Until then: create the structure rules/jurisdictions/<code>/ and an empty SOURCES.md, and write no rule from memory.
- Every rule carries an official source reference, effective and expiry dates, a version, and a reviewed_by field (null by default). The engine marks any result derived from an unreviewed rule as "not approved" visibly in the UI and in reports.
- E-invoice schemas come from the official authority only. If they are unavailable, say so and do not build the validator on guesses.

A6) PLUGIN SECURITY AND KEYS (an ADR is required before implementation)
- Python offers no secure isolation inside the same process. Anything called a "sandbox" and relied on as a security boundary must run outside the process (an isolated process using OS limits such as Windows Job Objects, or WASM), with a written threat model and explicit limits on network, files, memory, and time.
- Document what the isolation protects against and what it does not. If a plugin runs with the app's own privileges, call it "trusted" and do not claim isolation.
- Keys: no signing or license keys in the repository. Signing happens in CI through secrets/OIDC. The app embeds only a public key for verification, with a rotation and revocation mechanism, plus tests that reject expired, tampered, and wrongly-signed files.

A7) GAPS IN THE ORIGINAL SPEC
- RBAC in a local app: write an ADR stating who enforces it and what it actually protects. If it cannot be enforced locally, call it "workflow organization", not "security".
- Privacy: PII handling, retention periods, "delete this project and all its copies", and a data-protection compliance checklist for a qualified professional to review (not a compliance claim).
- Licenses: a license report for every component (PySide6 and its linking terms, Tesseract/PaddleOCR and models, Datashader, fonts) in docs/sources/ and shipped with the installer.
- Optional local assistant (omni.assistant), opt-in, fully offline: turns an Arabic or English command into steps in the operation log, shown for my review. It never executes without confirmation, makes no external calls, and is measured on a separate command test set.

A8) CHART COVERAGE GAPS
- Create docs/chart-coverage.md: each required chart type with status (drawn / tested / golden / rejected and why). Include the 8 undrawn marks and small_multiples. Either close each gap or record a deferral decision with a reason.

A9) DOMAIN-EXPERT SIGN-OFF GATES
- docs/signoff/: for every audit, tax, and sampling pack, a file listing the formula or procedure used, its reference, and its status (unreviewed / reviewed by <name> on <date>).
- Tests must show that the code equals the chosen formula, and must state explicitly that this does NOT prove the formula itself is correct. Use an independent reference for each formula (a published reference or a second implementation). If unsure, say so.

A10) DELIVERY STYLE
- Do not print all code in the reply. Push to the repository and deliver a report: PR link, files changed, new tests, counts before/after, CI results, benchmarks with their machine, and "not tested".
- Never say something works if it was not actually run. Do not modify an existing test unless the reason is written in the PR.

ORDER
A1, A2, A3, A4, A6, A5, A7, A8, A9. Do A1 and A2 first, send me the report, then stop and wait for "approved" before continuing.

## Approved implementation notes

- See [the CI and delivery ADR](docs/adr/0006-phase05-ci-and-delivery.md).
- Reference machine: the owner's Windows laptop. Until it runs the benchmark, reference-machine results are `not measured`.
