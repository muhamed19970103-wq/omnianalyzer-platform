"""Commercial state that lives on this machine: the licence, the updates, the trial.

Nothing here talks to a server. The trial is a signed local file that records the
day it started, a licence is an Ed25519-signed document verified against the
public key this build trusts, and an update is a signed manifest plus the archive
it names. The application can say plainly where it stands without a network and
without pretending to protect anything a determined reader could not rebuild from
this source: what the signatures buy is that a *customer* cannot be handed a
modified licence or a modified update, which is the threat that actually costs
someone money.

The Qt surface is deliberately not imported here. ``omni.commercial.licence_ui``
and ``omni.commercial.wiring`` are imported by the desktop composition root only,
so a headless run, the CLI and the tests keep working on a machine with no Qt.
"""

from omni.commercial.activation import (
    ActivationResult,
    ExpiryDecision,
    LicenceStatus,
    activate_from_file,
    activate_from_key,
    decide,
    decode_key,
    encode_key,
    load_trusted_keys,
    require,
    resolve_status,
    start_trial,
)
from omni.commercial.demo import DemoSession, begin_session, detect_session
from omni.commercial.licence import (
    TRIAL_DAYS,
    Licence,
    LicenceState,
    read_licence,
    write_licence,
    write_trial,
)
from omni.commercial.state import (
    UpdatePaths,
    licence_file,
    state_root,
    today_local,
    trial_file,
)
from omni.commercial.support import (
    BUNDLE_VERSION,
    SupportBundle,
    build_bundle,
    environment_facts,
)
from omni.commercial.updater import (
    Downloaded,
    InstallRecord,
    StagedUpdate,
    UpdateError,
    UpdateInstallError,
    UpdateIntegrityError,
    apply_pending,
    download_update,
    mark_pending,
    read_history,
    rollback_last,
    stage_update,
)
from omni.commercial.updates import (
    MANIFEST_VERSION,
    SIGNED_MANIFEST_VERSION,
    UPDATE_FORMAT,
    SignedUpdate,
    UpdateManifest,
    UpdateNotice,
    UpdateStatus,
    parse_version,
    read_notice,
    read_signed_manifest,
    sign_manifest,
    verify_signed_manifest,
)

__all__ = [
    "BUNDLE_VERSION",
    "DEMO_VERSION",
    "MANIFEST_VERSION",
    "SIGNED_MANIFEST_VERSION",
    "TRIAL_DAYS",
    "UPDATE_FORMAT",
    "ActivationResult",
    "DemoSession",
    "Downloaded",
    "ExpiryDecision",
    "InstallRecord",
    "Licence",
    "LicenceState",
    "LicenceStatus",
    "SignedUpdate",
    "StagedUpdate",
    "SupportBundle",
    "UpdateError",
    "UpdateInstallError",
    "UpdateIntegrityError",
    "UpdateManifest",
    "UpdateNotice",
    "UpdatePaths",
    "UpdateStatus",
    "activate_from_file",
    "activate_from_key",
    "apply_pending",
    "begin_session",
    "build_bundle",
    "decide",
    "decode_key",
    "detect_session",
    "download_update",
    "encode_key",
    "environment_facts",
    "licence_file",
    "load_trusted_keys",
    "mark_pending",
    "parse_version",
    "read_history",
    "read_licence",
    "read_notice",
    "read_signed_manifest",
    "require",
    "resolve_status",
    "rollback_last",
    "sign_manifest",
    "stage_update",
    "start_trial",
    "state_root",
    "today_local",
    "trial_file",
    "verify_signed_manifest",
    "write_licence",
    "write_trial",
]
