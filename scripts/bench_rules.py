"""Measure the Phase 6 rules engine: tests, conflicts, detection rates, signing.

Every number printed here comes from a run against the generated corpus in
``tests/corpus_rules.py``.
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))

import corpus_rules
from omni.rules.checksums import validate
from omni.rules.conflicts import conflict_report
from omni.rules.engine import evaluate_pack
from omni.rules.loader import validate_rule_pack
from omni.rules.normalize import fold, parse_date_text
from omni.rules.quality import evaluate_checks, standard_checks
from omni.rules.signing import generate_key, load_key, sign_pack, verify_pack
from omni.rules.testing import measure_detection, run_pack_tests

VARIANT_PAIRS = [
    ("أحمد", "احمد"),
    ("إبراهيم", "ابراهيم"),
    ("آمنة", "امنة"),
    ("مصطفى", "مصطفي"),
    ("فاطمة", "فاطمه"),
    ("مُحَمَّد", "محمد"),
    ("عبدُ الله", "عبد الله"),
    ("محمـــد", "محمد"),
    ("شَرِكَة النِيل", "شركه النيل"),
    ("مؤمن", "مومن"),
    ("مسؤول", "مسوول"),
    ("١٢٣", "123"),
    ("١٢٣٤٥٦٧٨٩٠", "1234567890"),
    ("۰۱۲۳۴۵", "012345"),
]

CHECKSUM_CASES = [
    ("iban", "EG380019000500000000263180002"),
    ("iban", "EG380019000500000000263180003"),
    ("iban", "SA0380000000608010167519"),
    ("luhn", "4111111111111111"),
    ("luhn", "4111111111111112"),
    ("ean", "4006381333931"),
    ("ean", "4006381333932"),
    ("eg-tr", "123456789"),
    ("eg-tr", "12345"),
    ("sa-vat", "300000000000003"),
    ("ae-tr", "100000000000003"),
]


def main() -> int:
    """Run every measurement and write the JSON report."""
    report: dict[str, object] = {}
    main_pack = validate_rule_pack(corpus_rules.main_pack())
    alt_pack = validate_rule_pack(corpus_rules.conflict_pack())
    cap_pack = validate_rule_pack(corpus_rules.cap_pack())

    tests = run_pack_tests(main_pack)
    print(f"pack tests: {tests.passed}/{len(tests.results)} passed, {tests.failed} failed")
    report["pack_tests"] = tests.to_dict()

    alone = conflict_report([main_pack])
    both = conflict_report([main_pack, alt_pack, cap_pack])
    print(f"conflicts: one pack {alone['conflicts']}, three packs {both['conflicts']}")
    for item in both["items"]:
        print(f"  {item['kind']:26s} {item['rule_a']} vs {item['rule_b']}: {item['reason']}")
    report["conflicts"] = {"single_pack": alone, "three_packs": both}

    plan: list[tuple[str, int, str]] = []
    kinds = [
        "missing_value",
        "duplicate_key",
        "out_of_range",
        "bad_checksum",
        "unknown_code",
        "wrong_sum",
    ]
    for offset, kind in enumerate(kinds):
        for repeat in range(3):
            plan.append(
                (
                    kind,
                    offset + repeat * 6,
                    {
                        "missing_value": "invoice_no",
                        "duplicate_key": "invoice_no",
                        "out_of_range": "total",
                        "bad_checksum": "iban",
                        "unknown_code": "currency",
                        "wrong_sum": "total",
                    }[kind],
                )
            )
    for repeat in range(3):
        plan.append(("date_order", repeat, "issue_date"))
    measurement = measure_detection(standard_checks(), corpus_rules.invoices(18), plan)
    print(
        f"seeded errors: {measurement['detected']}/{measurement['injected']} detected "
        f"(overall {measurement['overall_rate']})"
    )
    for kind, bucket in sorted(measurement["by_kind"].items()):
        print(
            f"  {kind:16s} injected={bucket['injected']} detected={bucket['detected']} rate={bucket['rate']}"
        )
    report["seeded"] = measurement

    clean = evaluate_checks(standard_checks(), corpus_rules.invoices(8))
    print(f"quality on clean rows: {len(clean.violations)} violations over {clean.rows} rows")
    report["quality_clean"] = clean.to_dict()

    equal = sum(1 for written, plain in VARIANT_PAIRS if fold(written) == fold(plain))
    dates = [
        parse_date_text(text) for text in ("2026-01-02", "٢ يناير ٢٠٢٦", "02/01/2026", "25/01/2026")
    ]
    print(f"arabic suite: {equal}/{len(VARIANT_PAIRS)} variant pairs fold equal")
    print(
        "dates: "
        + ", ".join(
            "ambiguous"
            if reading.ambiguous
            else (reading.value.isoformat() if reading.value else "none")
            for reading in dates
        )
    )
    report["arabic"] = {
        "variant_pairs": len(VARIANT_PAIRS),
        "folded_equal": equal,
        "dates": [reading.to_dict() for reading in dates],
    }

    results = [validate(kind, value) for kind, value in CHECKSUM_CASES]
    accepted = sum(1 for result in results if result.ok)
    print(
        f"checksums: {accepted} accepted, {len(results) - accepted} refused of {len(results)} cases"
    )
    report["checksums"] = {
        "cases": len(results),
        "accepted": accepted,
        "refused": len(results) - accepted,
        "detail": [result.to_dict() for result in results],
    }

    with tempfile.TemporaryDirectory() as tmp:
        key_path = Path(tmp) / "rules.key"
        generate_key(key_path)
        key = load_key(key_path)
        signature = sign_pack(main_pack, key)
        verified = verify_pack(main_pack, signature, key)
        tampered_data = main_pack.model_dump(mode="json")
        tampered_data["rules"][0]["message_en"] = "changed after signing"
        tampered = verify_pack(validate_rule_pack(tampered_data), signature, key)
        print(f"signing: signed pack {verified.status}, tampered pack {tampered.status}")
        report["signing"] = {
            "signed": verified.to_dict(),
            "tampered": tampered.to_dict(),
            "content_hash": signature.content_hash,
        }

    first = main_pack
    second = validate_rule_pack(
        corpus_rules.main_pack(
            rules=[
                corpus_rules.rate_rule("0.15"),
                corpus_rules.total_rule(),
                corpus_rules.date_rule(),
                corpus_rules.currency_rule(),
            ],
            version="1.1.0",
        )
    )
    version_conflicts = conflict_report([first, second])
    print(
        f"version conflicts: {version_conflicts['conflicts']} "
        f"({[item['kind'] for item in version_conflicts['items']]})"
    )
    report["version_conflicts"] = version_conflicts

    rows = corpus_rules.invoices(3)
    rows[0]["tax_id"] = "987654321"
    shape_only = evaluate_checks(standard_checks(), rows)
    print(
        f"shape-only tax id: {len([v for v in shape_only.violations if v.check_id == 'tax_id_valid'])} detected"
    )
    report["shape_only_limit"] = {
        "tax_id_violations": len(
            [v for v in shape_only.violations if v.check_id == "tax_id_valid"]
        ),
        "note": "a nine-digit wrong tax id cannot be caught: the number carries no check digit",
    }

    evaluation = evaluate_pack(
        main_pack, corpus_rules.invoices(1)[0], on_date=corpus_rules.evaluation_date()
    )
    print(f"one invoice through the pack: {evaluation.summary()}")
    report["evaluation"] = evaluation.summary()

    rows = corpus_rules.invoices(20000)
    started = time.perf_counter()
    for row in rows:
        evaluate_pack(main_pack, row, on_date=corpus_rules.evaluation_date())
    elapsed = time.perf_counter() - started
    print(
        f"throughput: {len(rows)} invoices x 4 rules in {elapsed:.2f} s "
        f"({len(rows) / elapsed:.0f} invoices/s)"
    )
    report["throughput"] = {
        "invoices": len(rows),
        "rules_per_pack": len(main_pack.rules),
        "seconds": round(elapsed, 3),
        "invoices_per_second": round(len(rows) / elapsed, 1),
    }

    target = Path("/tmp/phase6-rules.json")
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"written {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
