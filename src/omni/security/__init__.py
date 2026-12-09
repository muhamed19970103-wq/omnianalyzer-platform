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
from omni.security.rbac import (
    ROLE_PERMISSIONS,
    AccessControl,
    AccessDeniedError,
    Permission,
    Principal,
    Role,
)

__all__ = [
    "ROLE_PERMISSIONS",
    "AccessControl",
    "AccessDeniedError",
    "Finding",
    "MaskResult",
    "MaskingRecord",
    "Permission",
    "PiiKind",
    "Principal",
    "Role",
    "detect",
    "luhn_ok",
    "mask",
    "mask_frame",
]
