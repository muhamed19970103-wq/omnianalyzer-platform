"""Domain packs from plugins: a rule pack that arrives from outside the build.

A domain pack is a rule pack for a jurisdiction, a sector or a firm's own
method. It is not trusted because a plugin said so: it goes through the same
loader every shipped pack goes through, so an incomplete provenance chain or an
unknown field is refused with the loader's own words.
"""

from __future__ import annotations

from omni.plugins import extensions
from omni.plugins.manifest import PluginKind, PluginManifest
from omni.rules.loader import validate_rule_pack
from omni.rules.models import RulePack

__all__ = ["domain_pack_plugins", "load_plugin_rule_pack"]


def domain_pack_plugins() -> tuple[PluginManifest, ...]:
    """The domain-pack plugins this build has loaded, by id."""
    registry = extensions.active_registry()
    if registry is None:
        return ()
    return registry.of_kind(PluginKind.DOMAIN_PACK)


def load_plugin_rule_pack(plugin_id: str) -> RulePack:
    """Ask a domain-pack plugin for its pack document and validate it as a rule pack."""
    document = extensions.call_domain_pack(plugin_id)
    return validate_rule_pack(document, source_name=f"plugin:{plugin_id}")
