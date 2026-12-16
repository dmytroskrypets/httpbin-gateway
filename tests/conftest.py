from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack

import httpx
import pytest
from fastapi import FastAPI
from pydantic import HttpUrl

from httpbin_gateway.config import Settings
from httpbin_gateway.main import create_app

type Handler = Callable[[httpx.Request], httpx.Response]
type AppFactory = Callable[[Handler], Awaitable[FastAPI]]
type ClientFactory = Callable[[Handler], Awaitable[httpx.AsyncClient]]

UPSTREAM_URL = "http://upstream.test"


@pytest.fixture
async def make_app() -> AsyncIterator[AppFactory]:
    """Build a started app whose upstream is served by ``handler``."""
    async with AsyncExitStack() as stack:

        async def factory(handler: Handler) -> FastAPI:
            app = create_app(
                Settings(upstream_url=HttpUrl(UPSTREAM_URL)),
                transport=httpx.MockTransport(handler),
            )
            await stack.enter_async_context(app.router.lifespan_context(app))
            return app

        yield factory


@pytest.fixture
async def make_client(make_app: AppFactory) -> AsyncIterator[ClientFactory]:
    """An HTTP client for an app whose upstream is served by ``handler``."""
    async with AsyncExitStack() as stack:

        async def factory(handler: Handler) -> httpx.AsyncClient:
            app = await make_app(handler)
            return await stack.enter_async_context(
                httpx.AsyncClient(
                    transport=httpx.ASGITransport(app), base_url="http://gateway.test"
                )
            )

        yield factory
