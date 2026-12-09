"""Per-project money settings: which rounding law, how many places.

The rounding law is a project choice, not a global one. The default is half up
(the Egyptian practice the project was set up with), and a project may declare
another law from :data:`omni.fiscal.money.LAWS` and a different number of places
per currency. The settings travel as plain JSON so they can sit inside the
project file, and a setting nobody declared is refused rather than guessed.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from omni.fiscal.money import LAWS, MoneyError, as_decimal, round_by_law

__all__ = ["DEFAULT_LAW", "DEFAULT_PLACES", "MoneySettings", "SettingsError"]

DEFAULT_LAW = "half_up"
DEFAULT_PLACES = 2
MAX_PLACES = 8


class SettingsError(ValueError):
    """Raised when a project's money settings are not usable."""


@dataclass(frozen=True)
class MoneySettings:
    """Rounding law and decimal places for one project."""

    law: str = DEFAULT_LAW
    places: int = DEFAULT_PLACES
    currency_places: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Normalise currency codes, then refuse an unknown law or a bad place count."""
        object.__setattr__(
            self,
            "currency_places",
            {str(k).upper(): v for k, v in dict(self.currency_places).items()},
        )
        if self.law not in LAWS:
            raise SettingsError(f"unknown rounding law {self.law!r}; known: {sorted(LAWS)}")
        for label, value in (("places", self.places), *self.currency_places.items()):
            if isinstance(value, bool) or not isinstance(value, int):
                raise SettingsError(f"{label} must be an integer")
            if not 0 <= value <= MAX_PLACES:
                raise SettingsError(f"{label}={value} is outside 0 to {MAX_PLACES}")

    def places_for(self, currency: str | None) -> int:
        """Places for ``currency``, or the project default."""
        if currency is None:
            return self.places
        return self.currency_places.get(currency.upper(), self.places)

    def round(self, value: Any, currency: str | None = None) -> Decimal:
        """Round an amount under the project's law; floats are refused."""
        try:
            return round_by_law(as_decimal(value), self.law, places=self.places_for(currency))
        except MoneyError as exc:
            raise SettingsError(str(exc)) from exc

    def to_dict(self) -> dict[str, Any]:
        """Canonical, JSON-safe form."""
        return {
            "law": self.law,
            "places": self.places,
            "currency_places": {k.upper(): v for k, v in sorted(self.currency_places.items())},
        }

    def to_json(self) -> str:
        """Stable JSON text for the project file."""
        return json.dumps(self.to_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> MoneySettings:
        """Read settings; an absent block means the defaults, unknown keys are refused."""
        if raw is None:
            return cls()
        unknown = sorted(set(raw) - {"law", "places", "currency_places"})
        if unknown:
            raise SettingsError(f"unknown money settings: {unknown}")
        return cls(
            law=str(raw.get("law", DEFAULT_LAW)),
            places=raw.get("places", DEFAULT_PLACES),
            currency_places={
                str(k).upper(): v for k, v in dict(raw.get("currency_places") or {}).items()
            },
        )

    @classmethod
    def from_json(cls, text: str) -> MoneySettings:
        """Read settings from JSON text."""
        try:
            return cls.from_dict(json.loads(text))
        except json.JSONDecodeError as exc:
            raise SettingsError(f"money settings are not valid JSON: {exc}") from exc
