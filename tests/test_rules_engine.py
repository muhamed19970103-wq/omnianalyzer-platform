"""Tests for the rule expression evaluator and the rules engine."""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent))

import corpus_rules
from omni.rules.engine import evaluate_pack, evaluate_rule, jurisdiction_matches
from omni.rules.evaluator import (
    EvaluationContext,
    EvaluationError,
    FxRate,
    FxTable,
    evaluate,
)
from omni.rules.loader import RulePackError, load_rule_pack, validate_rule_pack
from omni.rules.models import Expression, FieldSpec, Jurisdiction

EG = Jurisdiction(country_code="EG")
DAY = corpus_rules.evaluation_date()


def ctx(**values: object) -> EvaluationContext:
    """An evaluation context over the given values."""
    return EvaluationContext(record=values, on_date=DAY, jurisdiction=EG)


class TestArithmetic:
    def test_decimal_arithmetic_is_exact(self) -> None:
        """Money arithmetic stays exact."""
        expression = Expression(op="add", args=[Expression(ref="a"), Expression(ref="b")])
        result = evaluate(expression, ctx(a="0.1", b="0.2"))
        assert result == Decimal("0.3")
        assert str(result) == "0.3"

    def test_round_follows_decimal(self) -> None:
        """Rounding is Decimal rounding, not float."""
        expression = Expression(
            op="round",
            args=[
                Expression(op="mul", args=[Expression(ref="a"), Expression(const="0.14")]),
                Expression(const="2"),
            ],
        )
        assert evaluate(expression, ctx(a="1234.56")) == Decimal("172.84")

    def test_abs_and_neg(self) -> None:
        """Abs and neg work on Decimal values."""
        assert evaluate(Expression(op="abs", args=[Expression(ref="a")]), ctx(a="-5")) == Decimal(
            "5"
        )
        assert evaluate(Expression(op="neg", args=[Expression(ref="a")]), ctx(a="5")) == Decimal(
            "-5"
        )

    def test_division_by_zero_is_an_error(self) -> None:
        """Dividing by zero raises a typed error."""
        expression = Expression(op="div", args=[Expression(ref="a"), Expression(ref="b")])
        with pytest.raises(EvaluationError) as error:
            evaluate(expression, ctx(a="1", b="0"))
        assert error.value.code == "OMNI-RULES-018"


class TestOperators:
    def test_comparisons_and_boolean_ops(self) -> None:
        """Comparisons and the boolean operators agree."""
        assert evaluate(
            Expression(op="gt", args=[Expression(ref="a"), Expression(const="5")]), ctx(a="6")
        )
        assert evaluate(
            Expression(
                op="and",
                args=[
                    Expression(op="ge", args=[Expression(ref="a"), Expression(const="6")]),
                    Expression(
                        op="not",
                        args=[
                            Expression(op="eq", args=[Expression(ref="a"), Expression(const="7")])
                        ],
                    ),
                ],
            ),
            ctx(a="6"),
        )
        assert evaluate(
            Expression(op="or", args=[Expression(const="false"), Expression(const="true")]), ctx()
        )

    def test_in_between_and_null(self) -> None:
        """Membership, range and null checks."""
        assert evaluate(
            Expression(
                op="in",
                args=[Expression(ref="c"), Expression(const="EGP"), Expression(const="USD")],
            ),
            ctx(c="EGP"),
        )
        assert evaluate(
            Expression(
                op="between",
                args=[Expression(ref="n"), Expression(const="1"), Expression(const="10")],
            ),
            ctx(n="5"),
        )
        assert evaluate(Expression(op="is_null", args=[Expression(ref="x")]), ctx(x=None))

    def test_string_and_date_operators(self) -> None:
        """Text and date operators."""
        assert evaluate(Expression(op="len", args=[Expression(ref="s")]), ctx(s="أحمد")) == 4
        assert evaluate(Expression(op="lower", args=[Expression(ref="s")]), ctx(s="ABC")) == "abc"
        assert evaluate(
            Expression(op="startswith", args=[Expression(ref="s"), Expression(const="INV")]),
            ctx(s="INV-1"),
        )
        assert evaluate(
            Expression(op="contains", args=[Expression(ref="s"), Expression(const="2026")]),
            ctx(s="INV-2026-1"),
        )
        assert evaluate(
            Expression(
                op="date_between",
                args=[
                    Expression(ref="d"),
                    Expression(const="2026-01-01"),
                    Expression(const="2026-12-31"),
                ],
            ),
            ctx(d="2026-06-01"),
        )


class TestErrors:
    def test_missing_field(self) -> None:
        """A missing field is a typed error."""
        with pytest.raises(EvaluationError) as error:
            evaluate(Expression(ref="absent"), ctx())
        assert error.value.code == "OMNI-RULES-011"

    def test_wrong_type(self) -> None:
        """A value that is not the declared type is a typed error."""
        spec = FieldSpec(
            name="total",
            dtype="money",
            required=True,
            description_ar="الإجمالي",
            description_en="the total",
        )
        context = EvaluationContext(
            record={"total": "abc"}, on_date=DAY, jurisdiction=EG, specs={"total": spec}
        )
        with pytest.raises(EvaluationError) as error:
            evaluate(Expression(ref="total"), context)
        assert error.value.code == "OMNI-RULES-012"


class TestFx:
    def test_conversion_uses_the_rate_for_the_day(self) -> None:
        """A rate inside the age limit is used."""
        table = FxTable(rates=(FxRate("USD", "EGP", Decimal("50.25"), date(2026, 6, 1)),))
        assert table.rate("USD", "EGP", DAY) == Decimal("50.25")
        assert table.rate("EGP", "EGP", DAY) == Decimal("1")

    def test_a_stale_rate_is_refused(self) -> None:
        """A rate older than the table allows is refused."""
        table = FxTable(
            rates=(FxRate("USD", "EGP", Decimal("50.25"), date(2026, 1, 1)),), max_age_days=3
        )
        with pytest.raises(EvaluationError) as error:
            table.rate("USD", "EGP", DAY)
        assert error.value.code == "OMNI-RULES-013"

    def test_a_missing_pair_is_refused(self) -> None:
        """A pair with no rate is refused."""
        with pytest.raises(EvaluationError) as error:
            FxTable(rates=()).rate("USD", "EGP", DAY)
        assert error.value.code == "OMNI-RULES-014"


@pytest.fixture(scope="module")
def pack():
    """The main sample pack."""
    return validate_rule_pack(corpus_rules.main_pack())


class TestRuleEvaluation:
    def test_a_good_invoice_passes_every_rule(self, pack) -> None:
        """A clean invoice has no violations and no errors."""
        row = corpus_rules.invoices(1)[0]
        result = evaluate_pack(pack, row, on_date=DAY)
        assert result.summary()["violations"] == 0
        assert result.summary()["errors"] == 0
        assert len(result.outcomes) == 4

    def test_a_wrong_total_is_a_violation(self, pack) -> None:
        """A wrong total is reported with its message and severity."""
        row = dict(corpus_rules.invoices(1)[0], total="9999.00")
        result = evaluate_pack(pack, row, on_date=DAY)
        assert [outcome.rule_id for outcome in result.violations] == ["VAT-EG-TOTAL-01"]
        assert result.violations[0].severity.value == "critical"
        assert result.violations[0].message_ar

    def test_a_missing_input_is_an_error_not_a_pass(self, pack) -> None:
        """A missing input is an error, never a silent pass."""
        row = dict(corpus_rules.invoices(1)[0])
        row.pop("currency")
        result = evaluate_pack(pack, row, on_date=DAY)
        assert [outcome.rule_id for outcome in result.errors] == ["INV-EG-CURRENCY-01"]

    def test_a_date_outside_the_window_is_skipped(self, pack) -> None:
        """Out of force rules are reported as skipped."""
        result = evaluate_pack(pack, corpus_rules.invoices(1)[0], on_date=date(2027, 6, 1))
        assert result.summary()["skipped"] == 4
        assert result.summary()["violations"] == 0

    def test_another_jurisdiction_is_skipped(self, pack) -> None:
        """A rule does not run outside its jurisdiction."""
        rule = pack.rules[0]
        assert not jurisdiction_matches(rule.jurisdiction, Jurisdiction(country_code="SA"))
        outcome = evaluate_rule(
            rule,
            {"subtotal": "1000.00", "tax": "140.00"},
            on_date=DAY,
            jurisdiction=Jurisdiction(country_code="SA"),
        )
        assert outcome.status == "skipped"

    def test_rules_run_in_rule_id_order(self, pack) -> None:
        """Evaluation order is deterministic."""
        result = evaluate_pack(pack, corpus_rules.invoices(1)[0], on_date=DAY)
        ids = [outcome.rule_id for outcome in result.outcomes]
        assert ids == sorted(ids)

    def test_the_report_carries_the_pack_identity(self, pack) -> None:
        """The evaluation names the pack, its version and its hash."""
        result = evaluate_pack(pack, corpus_rules.invoices(1)[0], on_date=DAY)
        assert result.content_hash == pack.content_hash
        assert result.version == "1.0.0"


class TestYamlPacks:
    """The spec allows JSON or YAML; both must reach the engine identically."""

    def test_a_yaml_pack_evaluates_like_its_json_twin(self, tmp_path: Path) -> None:
        """A pack written as YAML loads, validates and evaluates to the same verdicts."""
        data = corpus_rules.main_pack()
        yaml_path = tmp_path / "pack.yaml"
        yaml_path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        from_yaml = load_rule_pack(yaml_path)
        from_json = validate_rule_pack(data)
        record = corpus_rules.invoices(1)[0]
        left = evaluate_pack(from_yaml, record, on_date=DAY)
        right = evaluate_pack(from_json, record, on_date=DAY)
        assert left.content_hash == right.content_hash
        assert [outcome.status for outcome in left.outcomes] == [
            outcome.status for outcome in right.outcomes
        ]

    def test_a_yaml_pack_that_is_not_a_mapping_is_refused(self, tmp_path: Path) -> None:
        """A YAML list is a typed refusal that names the file."""
        path = tmp_path / "broken.yaml"
        path.write_text("- not\n- a pack\n", encoding="utf-8")
        with pytest.raises(RulePackError, match="mapping at the top level"):
            load_rule_pack(path)
