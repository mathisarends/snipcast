from collections.abc import AsyncGenerator

from dishka import Provider, Scope, provide

from snipcast.auth import SignIn
from snipcast.config import Config


class AccountProvider(Provider):
    scope = Scope.APP

    @provide
    async def sign_in(self, config: Config) -> AsyncGenerator[SignIn]:
        sign_in = SignIn(config.data_dir)
        yield sign_in
        await sign_in.cancel()
