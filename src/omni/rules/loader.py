"""Loading and validating rule packs from disk.

The loader is the only way a rule pack enters the engine. It accepts JSON or
YAML, validates the full schema, and refuses a pack whose provenance chain is
incomplete. Nothing in this module evaluates a rule; evaluation belongs to the
rules engine delivered in Phase 6.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from omni.core.exceptions import OmniError
from omni.rules.models import RulePack


class RulePackError(OmniError):
    """Raised when a rule pack cannot be loaded or is invalid."""

    def __init__(self, message: str, *, path: str | None = None, detail: str | None = None) -> None:
        """Attach the file path and the full list of validation problems."""
        context: dict[str, Any] = {}
        if path is not None:
            context["path"] = path
        if detail is not None:
            context["detail"] = detail
        super().__init__(message, code="OMNI-RULES-001", context=context)


def _parse(path: Path) -> Any:
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RulePackError("cannot read rule pack file", path=str(path), detail=str(exc)) from exc
    try:
        if suffix in {".yaml", ".yml"}:
            return yaml.safe_load(text)
        if suffix == ".json":
            return json.loads(text)
    except (yaml.YAMLError, json.JSONDecodeError) as exc:
        raise RulePackError(
            "rule pack is not valid YAML/JSON", path=str(path), detail=str(exc)
        ) from exc
    raise RulePackError("unsupported rule pack extension; use .json, .yaml or .yml", path=str(path))


def validate_rule_pack(data: Any, *, source_name: str = "<memory>") -> RulePack:
    """Validate an already-parsed rule pack document and return the model.

    Raises :class:`RulePackError` listing every validation failure, because a pack
    author needs the whole list, not the first error.
    """
    if not isinstance(data, dict):
        raise RulePackError("rule pack must be a mapping at the top level", path=source_name)
    try:
        return RulePack.model_validate(data)
    except ValidationError as exc:
        problems = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error["loc"])
            problems.append(f"{location}: {error['msg']}")
        raise RulePackError(
            f"rule pack failed validation with {len(problems)} problem(s)",
            path=source_name,
            detail="; ".join(problems),
        ) from exc


def load_rule_pack(path: str | Path) -> RulePack:
    """Read, parse and validate a rule pack file."""
    file_path = Path(path)
    return validate_rule_pack(_parse(file_path), source_name=str(file_path))
