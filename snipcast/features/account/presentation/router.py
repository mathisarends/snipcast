from fastapi import Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi_canon import Inject, Router
from starlette.background import BackgroundTask

from snipcast.auth import SignIn
from snipcast.catalog import Catalog
from snipcast.config import Config
from snipcast.models import SignInError
from snipcast.sync import try_refresh

from .errors import sign_in_failed

router = Router(namespace="snipcast")


@router.get(
    "/login",
    operation_id="login",
    status_code=303,
    response_model=None,
    response_class=RedirectResponse,
    raises=[sign_in_failed],
)
async def login(request: Request, sign_in: Inject[SignIn]) -> RedirectResponse:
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
    response_model=None,
    response_class=PlainTextResponse,
    raises=[sign_in_failed],
)
async def finish_login(
    sign_in: Inject[SignIn],
    catalog: Inject[Catalog],
    config: Inject[Config],
    *,
    state: str,
    code: str | None = None,
    iss: str | None = None,
) -> PlainTextResponse:
    await sign_in.finish(state, code, iss)
    return PlainTextResponse(
        "Snipd is connected. Snipcast is importing your library. You can close this tab.",
        background=BackgroundTask(try_refresh, catalog, config),
    )
