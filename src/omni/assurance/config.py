"""The audit pack's editable settings: roles, conflicts and planted fraud rates.

A chartered accountant changes these numbers per client without touching code, so
they live in a JSON file that is read and validated before use. An unknown fraud
type, a conflict naming a role that does not exist, or a rate outside zero to one
is refused with the offending value named, not silently ignored.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from omni.assurance.corpus import DEFAULT_RATES
from omni.assurance.journal import DEFAULT_WEEKEND, REVERSAL_WINDOW_DAYS
from omni.assurance.sod import DEFAULT_CONFLICTS, DEFAULT_ROLES

#: A conflict names two roles.
CONFLICT_PAIR = 2
#: The smallest round base that still means "a round number".
MIN_ROUND_BASE = 10
#: Monday is zero and Sunday is six.
MAX_WEEKDAY = 6


class ConfigError(ValueError):
    """A settings file that cannot be applied as written."""


@dataclass(frozen=True, slots=True)
class AuditConfig:
    """Roles, conflicting pairs, planted rates and the journal-test parameters."""

    roles: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ROLES))
    conflicts: tuple[tuple[str, str], ...] = DEFAULT_CONFLICTS
    fraud_rates: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_RATES))
    round_base: int = 1000
    weekend: tuple[int, ...] = DEFAULT_WEEKEND
    #: The approval limit a split-transaction test measures against. No limit
    #: declared means the test does not run, because there is no line to split under.
    approval_limit: Decimal | None = None
    #: How many days a reversal may lag the line it undoes.
    reversal_window_days: int = REVERSAL_WINDOW_DAYS
    #: The zone the business hours are stated in, so an after-hours posting is
    #: judged on the client's clock and not on the offset the export happened to use.
    business_tz: str | None = None

    @property
    def business_zone(self) -> ZoneInfo | None:
        """The declared zone as a ``tzinfo``, or ``None`` when the client declared none."""
        return None if self.business_tz is None else ZoneInfo(self.business_tz)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-ready view, which is also the file format."""
        return {
            "roles": dict(self.roles),
            "conflicts": [list(pair) for pair in self.conflicts],
            "fraud_rates": dict(self.fraud_rates),
            "round_base": self.round_base,
            "weekend": list(self.weekend),
            "approval_limit": (
                None if self.approval_limit is None else format(self.approval_limit, "f")
            ),
            "reversal_window_days": self.reversal_window_days,
            "business_tz": self.business_tz,
        }


def default_config() -> AuditConfig:
    """The declared defaults, which are also what an empty file falls back to."""
    return AuditConfig()


def _check_rates(rates: dict[str, float]) -> dict[str, float]:
    unknown = set(rates) - set(DEFAULT_RATES)
    if unknown:
        raise ConfigError(f"unknown fraud type: {sorted(unknown)}")
    for name, share in rates.items():
        if not 0 <= float(share) < 1:
            raise ConfigError(f"rate for {name} must be between zero and one, got {share}")
    return {name: float(share) for name, share in rates.items()}


def _approval_limit(value: Any) -> Decimal | None:
    """The approval limit from the file, or ``None`` when the client declared none."""
    if value is None:
        return None
    try:
        limit = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise ConfigError(f"approval_limit is not a number: {value!r}") from error
    if limit <= 0:
        raise ConfigError(f"approval_limit must be positive, got {value!r}")
    return limit


def _business_tz(value: Any) -> str | None:
    """The declared business timezone, checked by resolving it."""
    if value is None:
        return None
    name = str(value)
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ConfigError(f"business_tz is not a known timezone: {name!r}") from error
    return name


def parse_config(payload: dict[str, Any]) -> AuditConfig:
    """Build a validated configuration from the parsed file contents."""
    roles = {str(key): str(value) for key, value in payload.get("roles", DEFAULT_ROLES).items()}
    known = set(roles.values())
    conflicts: list[tuple[str, str]] = []
    # When the file declares its own roles but no conflicts, the declared default
    # matrix applies only to the roles that exist; a role the client does not have
    # cannot conflict with anything.
    declared = (
        payload["conflicts"]
        if "conflicts" in payload
        else [list(pair) for pair in DEFAULT_CONFLICTS if pair[0] in known and pair[1] in known]
    )
    for pair in declared:
        if len(pair) != CONFLICT_PAIR:
            raise ConfigError(f"a conflict needs two roles, got {pair}")
        first, second = str(pair[0]), str(pair[1])
        for role in (first, second):
            if role not in known:
                raise ConfigError(f"conflict names an undeclared role: {role}")
        conflicts.append((first, second))
    rates = _check_rates(payload.get("fraud_rates", DEFAULT_RATES))
    round_base = int(payload.get("round_base", 1000))
    if round_base < MIN_ROUND_BASE:
        raise ConfigError(f"round_base must be at least ten, got {round_base}")
    weekend = tuple(int(day) for day in payload.get("weekend", DEFAULT_WEEKEND))
    if any(day < 0 or day > MAX_WEEKDAY for day in weekend):
        raise ConfigError(f"weekend days must be weekday numbers, got {weekend}")
    approval_limit = _approval_limit(payload.get("approval_limit"))
    reversal_window_days = int(payload.get("reversal_window_days", REVERSAL_WINDOW_DAYS))
    if reversal_window_days < 0:
        raise ConfigError(f"reversal_window_days cannot be negative, got {reversal_window_days}")
    business_tz = _business_tz(payload.get("business_tz"))
    return AuditConfig(
        roles=roles,
        conflicts=tuple(conflicts),
        fraud_rates=rates,
        round_base=round_base,
        weekend=weekend,
        approval_limit=approval_limit,
        reversal_window_days=reversal_window_days,
        business_tz=business_tz,
    )


def load_config(path: str | Path) -> AuditConfig:
    """Read and validate a settings file. A missing file is an error, not a default."""
    target = Path(path)
    if not target.is_file():
        raise ConfigError(f"settings file not found: {target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ConfigError(f"settings file is not valid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise ConfigError("settings file must hold a JSON object")
    return parse_config(payload)


def save_config(config: AuditConfig, path: str | Path) -> Path:
    """Write the configuration as the JSON file the loader reads."""
    target = Path(path)
    target.write_text(
        json.dumps(config.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return target
