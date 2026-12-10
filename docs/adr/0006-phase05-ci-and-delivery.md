# Phase 0.5: private delivery and CI costs

## Decision

No direct pushes to main. Use one branch and PR per approved step only after
repo privacy and audience are verified. Private prompt material stays local
while the repository is public. The v0.1.5 tag remains on the tested commit.

The only automatic workflow approved here is the bounded Ubuntu PR check for
lint, types, architecture, tokens and Ubuntu tests. Leave the Windows suite,
nightly-style checks, parser input tests and soak on manual dispatch. Do not
turn on scheduled work before the account's allowance and remaining usage are
verified. Enable PR execution remotely only once a hard no-overage control is
verified. The platform's included compute is not proof of remaining credit.

## Measurement

The reference machine is the owner's Windows laptop. Historical Linux results
are labeled and don't count as a reference pass. Reference thresholds cannot be
activated until measured results exist. Windows GitHub-hosted runners are
Windows Server, and installer smoke there does not prove Windows 10/11 desktop.

## Consequences

Private-repository native security checks can depend on entitlement. Treat
unavailable checks as unavailable and document any separate alternatives.
An artifact or coverage report missing for a required gate is a failed gate.
