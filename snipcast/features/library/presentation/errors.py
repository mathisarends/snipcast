from fastapi_canon import Error

from snipcast.catalog import UnknownItemError
from snipcast.models import SignInRequiredError, SyncError

unknown_collection = Error(
    error=UnknownItemError,
    status=404,
    code="unknown_collection",
    detail="Unknown collection. Choose one from list_shows.",
)
sign_in_required = Error(
    error=SignInRequiredError,
    status=409,
    code="sign_in_required",
    detail=(
        "Open /login on the Snipcast server in a browser to connect Snipd, "
        "e.g. http://127.0.0.1:8765/login. Without an account, add feeds to "
        "snipcast.toml."
    ),
)
sync_failed = Error(error=SyncError, status=503, code="sync_failed", detail=str)
