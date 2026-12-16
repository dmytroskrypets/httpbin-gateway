"""Upstream failures and their mapping to gateway HTTP responses.

Every way the upstream can fail ends up as a 502, 503 or 504, never as a 500:
a 500 from the gateway means a bug in the gateway itself.
"""

import logging
from http import HTTPStatus

from fastapi import Request
from fastapi.responses import JSONResponse

from httpbin_gateway.schemas import ErrorResponse

logger = logging.getLogger(__name__)


class UpstreamError(Exception):
    """The upstream could not produce a usable response."""

    status_code: HTTPStatus = HTTPStatus.BAD_GATEWAY

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class UpstreamUnavailableError(UpstreamError):
    """The upstream could not be reached: DNS failure, refused or broken connection."""


class UpstreamTimeoutError(UpstreamError):
    """The upstream did not answer in time."""

    status_code = HTTPStatus.GATEWAY_TIMEOUT


class GatewayOverloadedError(UpstreamError):
    """No pooled connection to the upstream became free in time."""

    status_code = HTTPStatus.SERVICE_UNAVAILABLE


class UpstreamResponseError(UpstreamError):
    """The upstream answered, but with an error status or a body we cannot use."""


async def handle_upstream_error(request: Request, exc: UpstreamError) -> JSONResponse:
    logger.warning(
        "Upstream failure on %s %s: %s (cause: %r)",
        request.method,
        request.url.path,
        exc.detail,
        exc.__cause__,
    )
    return JSONResponse(
        ErrorResponse(detail=exc.detail).model_dump(),
        status_code=exc.status_code,
    )
