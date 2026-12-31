from fastapi_canon import Error

from snipcast.models import SignInError

sign_in_failed = Error(error=SignInError, status=409, code="sign_in_failed", detail=str)
