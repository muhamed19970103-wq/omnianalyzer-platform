"""Which features each edition grants, and what a licence's extras add.

The edition is the floor; a licence may name extra features on top of it. A name
this build does not know is ignored rather than refused: a licence minted by a
newer vendor has to stay usable on an older installation, and ignoring a name it
cannot honour is the only answer that does not lock a paying customer out. The
ignored names are still visible in the claims, so a support call can see them.
"""

from __future__ import annotations

from omni.licensing.models import Edition, Feature, LicenceClaims

#: The features an edition grants before any extras.
EDITION_FEATURES: dict[Edition, frozenset[Feature]] = {
    Edition.TRIAL: frozenset(
        {Feature.PROFILE, Feature.CHART, Feature.REPORT, Feature.NOTEBOOK, Feature.BATCH}
    ),
    Edition.STANDARD: frozenset(
        {
            Feature.PROFILE,
            Feature.CHART,
            Feature.REPORT,
            Feature.NOTEBOOK,
            Feature.BATCH,
            Feature.API,
            Feature.SERVICE,
        }
    ),
    Edition.PROFESSIONAL: frozenset(
        {
            Feature.PROFILE,
            Feature.CHART,
            Feature.REPORT,
            Feature.NOTEBOOK,
            Feature.BATCH,
            Feature.API,
            Feature.SERVICE,
            Feature.PLUGINS,
            Feature.CONNECTORS,
            Feature.OCR,
        }
    ),
    Edition.ENTERPRISE: frozenset(Feature),
}


def features_for(claims: LicenceClaims) -> frozenset[Feature]:
    """Everything this licence grants: the edition's set plus its known extras."""
    known = {feature.value for feature in Feature}
    extras = {Feature(name) for name in claims.extra_features if name in known}
    return EDITION_FEATURES[claims.edition] | extras


def allows(claims: LicenceClaims, feature: Feature) -> bool:
    """Whether this licence grants one feature."""
    return feature in features_for(claims)


def unknown_extras(claims: LicenceClaims) -> tuple[str, ...]:
    """Extra feature names in the licence that this build does not know."""
    known = {feature.value for feature in Feature}
    return tuple(name for name in claims.extra_features if name not in known)
