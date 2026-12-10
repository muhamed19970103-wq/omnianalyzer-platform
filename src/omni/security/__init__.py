"""Security surfaces: who may do what (RBAC), and what counts as private data.

Nothing here touches Qt or storage. The pieces are plain objects so a caller can
ask a question and get an answer with a reason, instead of discovering a refusal
halfway through a write.
"""

from omni.security.pii import (
    Finding,
    MaskingRecord,
    MaskResult,
    PiiKind,
    detect,
    luhn_ok,
    mask,
    mask_frame,
)
from omni.security.purge import (
    PurgeRefusedError,
    PurgeReport,
    PurgeRequest,
    purge,
)
from omni.security.rbac import (
    ROLE_PERMISSIONS,
    AccessControl,
    AccessDeniedError,
    Permission,
    Principal,
    Role,
)
from omni.security.retention import (
    ArtifactKind,
    RetainedArtifact,
    RetentionPolicy,
)

__all__ = [
    "ROLE_PERMISSIONS",
    "AccessControl",
    "AccessDeniedError",
    "ArtifactKind",
    "Finding",
    "MaskResult",
    "MaskingRecord",
    "Permission",
    "PiiKind",
    "Principal",
    "PurgeRefusedError",
    "PurgeReport",
    "PurgeRequest",
    "RetainedArtifact",
    "RetentionPolicy",
    "Role",
    "detect",
    "luhn_ok",
    "mask",
    "mask_frame",
    "purge",
]
