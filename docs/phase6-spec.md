# Phase 6 spec, recorded only (not started)

Received from the user on 2026-12-08 at 5:49 AM EET, via main, verbatim:

> PHASE 6 - NORMALIZATION, VALIDATION, RULES ENGINE
> Deliver: declarative versioned rules engine (JSON/YAML, jurisdiction/date aware, sourced), data-quality rule library, schema contracts, normalization (names, addresses, Arabic text variants, dates, currencies with FX tables), checksum validators (IBAN, tax IDs), rule testing framework and rule-pack signing.
> Tests: rule unit tests, conflict detection between rules, seeded-error detection rates, Arabic normalization suites.

Two notes that came with it:

- Every rule carries its source and the dates it is in force. "jurisdiction/date
  aware" and "sourced" are part of the deliverable, not an extra.
- "seeded-error detection rates" means injecting a known number of errors and
  measuring the share that is caught, as a number.
- Signing a rule pack here is a local key or hash, not a purchased certificate.

Status: recorded only. Phase 4 is not delivered yet, and Phase 5 is recorded but
not started either. Nothing from Phase 6 may be built before Phases 4 and 5 are
delivered.
