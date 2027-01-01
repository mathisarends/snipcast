from fastapi import Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi_canon import CanonResponse, Inject, Router
from starlette.background import BackgroundTask

from snipcast.features.library.application.ports import SignInFlow
from snipcast.features.library.application.service import LibrarySync
from snipcast.features.library.domain.errors import SignInError
from snipcast.features.library.presentation import errors

router = Router(namespace="snipcast", raises=[errors.SIGN_IN_FAILED])


@router.get(
    "/login",
    operation_id="login",
    response=CanonResponse.empty(
        status=303, description="Redirect to Snipd sign-in", headers=["Location"]
    ),
)
async def login(request: Request, sign_in: Inject[SignInFlow]) -> RedirectResponse:
    if request.url.hostname not in {"127.0.0.1", "localhost"}:
        raise SignInError(
            "Open /login through 127.0.0.1 on the computer that runs Snipcast."
        )
    callback = request.url_for("finish_login").replace(hostname="127.0.0.1")
    url = await sign_in.start(str(callback))
    return RedirectResponse(url, status_code=303)


@router.get(
    "/login/callback",
    operation_id="finish_login",
    name="finish_login",
    response=CanonResponse(
        media_type="text/plain",
        schema={"type": "string"},
        description="Snipd sign-in confirmation",
    ),
)
async def finish_login(
    sign_in: Inject[SignInFlow],
    sync: Inject[LibrarySync],
    *,
    state: str,
    code: str | None = None,
    iss: str | None = None,
) -> PlainTextResponse:
    await sign_in.finish(state, code, iss)
    return PlainTextResponse(
        "Snipd is connected. Snipcast is importing your library. You can close this tab.",
        background=BackgroundTask(sync.try_refresh),
    )
