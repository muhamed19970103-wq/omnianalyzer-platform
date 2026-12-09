"""Consolidation tests: combine, eliminate what is declared, report the rest."""

from __future__ import annotations

from decimal import Decimal

import pytest

from omni.fiscal.consolidation import ConsolidationError, Entity, consolidate


def _entities() -> list[Entity]:
    return [
        Entity(
            "الأم", "EGP", {"cash": Decimal("100000"), "intercompany_receivable": Decimal("40000")}
        ),
        Entity(
            "التابعة", "EGP", {"cash": Decimal("50000"), "intercompany_payable": Decimal("-40000")}
        ),
    ]


class TestConsolidation:
    """Declared intercompany pairs are eliminated; equal amounts are not guessed."""

    def test_combines_balances(self) -> None:
        """Two entities with 100,000 and 50,000 cash combine to 150,000."""
        report = consolidate(_entities(), currency="EGP")
        assert report["combined"]["cash"] == "150000"
        assert report["entity_count"] == 2

    def test_declared_pair_is_eliminated(self) -> None:
        """The 40,000 receivable and payable are eliminated against each other."""
        report = consolidate(
            _entities(),
            currency="EGP",
            eliminations=[
                {
                    "debit_entity": "الأم",
                    "debit_account": "intercompany_receivable",
                    "credit_entity": "التابعة",
                    "credit_account": "intercompany_payable",
                }
            ],
        )
        assert report["eliminations"][0]["eliminated"] == "40000"
        assert report["eliminations"][0]["explained"] is True
        assert report["unexplained_eliminations"] == 0

    def test_unbalanced_pair_keeps_the_difference(self) -> None:
        """A 40,000 against 35,000 eliminates 35,000 and reports 5,000."""
        entities = [
            Entity("الأم", "EGP", {"intercompany_receivable": Decimal("40000")}),
            Entity("التابعة", "EGP", {"intercompany_payable": Decimal("-35000")}),
        ]
        report = consolidate(
            entities,
            currency="EGP",
            eliminations=[
                {
                    "debit_entity": "الأم",
                    "debit_account": "intercompany_receivable",
                    "credit_entity": "التابعة",
                    "credit_account": "intercompany_payable",
                }
            ],
        )
        row = report["eliminations"][0]
        assert row["eliminated"] == "35000"
        assert row["difference"] == "5000"
        assert row["explained"] is False
        assert report["unexplained_eliminations"] == 1

    def test_foreign_entity_without_conversion_is_refused(self) -> None:
        """A different currency without a conversion record is refused, not mixed."""
        entities = [Entity("فرع", "USD", {"cash": Decimal("100")})]
        with pytest.raises(ConsolidationError, match="no conversion record"):
            consolidate(entities, currency="EGP")

    def test_foreign_entity_with_conversion_is_accepted(self) -> None:
        """With a recorded conversion the entity is accepted as given."""
        entities = [
            Entity(
                "فرع",
                "USD",
                {"cash": Decimal("4850")},
                conversion={"rate": "48.50", "date": "2026-01-15"},
            )
        ]
        report = consolidate(entities, currency="EGP")
        assert report["entities"][0]["conversion"] == {"rate": "48.50", "date": "2026-01-15"}

    def test_unknown_entity_in_elimination_is_refused(self) -> None:
        """An elimination naming an entity outside the set is refused."""
        with pytest.raises(ConsolidationError, match="not in the set"):
            consolidate(
                _entities(),
                currency="EGP",
                eliminations=[
                    {
                        "debit_entity": "شركة أخرى",
                        "debit_account": "x",
                        "credit_entity": "الأم",
                        "credit_account": "y",
                    }
                ],
            )

    def test_empty_set_is_refused(self) -> None:
        """Nothing to consolidate has no answer."""
        with pytest.raises(ConsolidationError, match="no entities"):
            consolidate([], currency="EGP")
