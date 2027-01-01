from fastapi_canon.error import Conflict, NotFound, Unavailable

from snipcast.features.library.domain.errors import (
    SignInError,
    SignInRequiredError,
    SyncError,
)
from snipcast.storage.catalog import UnknownItemError

UNKNOWN_COLLECTION = NotFound(
    UnknownItemError,
    code="unknown_collection",
    detail="Unknown collection. Choose one from list_shows.",
)
SIGN_IN_REQUIRED = Conflict(
    SignInRequiredError,
    code="sign_in_required",
    detail=(
        "Open /login on the Snipcast server in a browser to connect Snipd, "
        "e.g. http://127.0.0.1:8765/login. Without an account, add feeds to "
        "snipcast.toml."
    ),
)
SYNC_FAILED = Unavailable(SyncError, code="sync_failed", detail=str)

SIGN_IN_FAILED = Conflict(SignInError, code="sign_in_failed", detail=str)
