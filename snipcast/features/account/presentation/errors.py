from fastapi_canon.error import Conflict

from snipcast.models import SignInError

SIGN_IN_FAILED = Conflict(SignInError, code="sign_in_failed", detail=str)
