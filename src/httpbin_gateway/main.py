"""Application factory.

Run with ``uvicorn --factory httpbin_gateway.main:create_app``.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

import httpx
from fastapi import FastAPI

from httpbin_gateway.api import router
from httpbin_gateway.config import Settings
from httpbin_gateway.errors import UpstreamError, handle_upstream_error
from httpbin_gateway.upstream import HttpbinClient


def create_app(
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the app. ``transport`` replaces the network layer, e.g. with a mock in tests."""
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One pooled client for the whole process: connections are reused across requests.
        async with httpx.AsyncClient(
            base_url=str(settings.upstream_url),
            timeout=settings.timeout,
            limits=settings.limits,
            transport=transport,
        ) as http:
            app.state.httpbin = HttpbinClient(http)
            yield

    app = FastAPI(
        title="httpbin gateway",
        version=version("httpbin-gateway"),
        lifespan=lifespan,
        max_body_size=settings.max_request_body_bytes,
    )
    app.include_router(router)
    app.exception_handler(UpstreamError)(handle_upstream_error)
    return app
