"""Thin async client for the httpbin upstream.

It owns the single place where transport-level exceptions and unusable
responses are turned into :class:`~httpbin_gateway.errors.UpstreamError`.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx
from pydantic import BaseModel, JsonValue, ValidationError

from httpbin_gateway.errors import (
    GatewayOverloadedError,
    UpstreamResponseError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)

type QueryParams = tuple[tuple[str, str], ...]


class HttpbinClient:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def fetch_model[M: BaseModel](
        self,
        model: type[M],
        method: str,
        path: str,
        *,
        params: QueryParams | None = None,
        json: JsonValue = None,
    ) -> M:
        """Send a request and validate the upstream's JSON body against ``model``."""
        response = await self._send(
            self._http.build_request(method, path, params=params, json=json)
        )
        try:
            return model.model_validate_json(response.content)
        except ValidationError as exc:
            raise UpstreamResponseError("Upstream returned an unexpected payload") from exc

    async def fetch_text(self, path: str) -> str:
        response = await self._send(self._http.build_request("GET", path))
        return response.text

    async def open_stream(self, path: str) -> httpx.Response:
        """Return as soon as the upstream's headers arrive, leaving the body unread.

        The caller owns the returned response and must ``aclose()`` it.
        """
        return await self._send(self._http.build_request("GET", path), stream=True)

    async def _send(self, request: httpx.Request, *, stream: bool = False) -> httpx.Response:
        with _translate_httpx_errors():
            response = await self._http.send(request, stream=stream)

        if not response.is_success:
            await response.aclose()
            raise UpstreamResponseError(f"Upstream responded with HTTP {response.status_code}")
        return response


@contextmanager
def _translate_httpx_errors() -> Iterator[None]:
    try:
        yield
    except httpx.PoolTimeout as exc:
        # Every pooled connection is busy: the gateway is saturated, the upstream may be fine.
        raise GatewayOverloadedError("Gateway is at capacity, retry later") from exc
    except httpx.TimeoutException as exc:
        raise UpstreamTimeoutError("Upstream did not respond in time") from exc
    except httpx.TransportError as exc:
        raise UpstreamUnavailableError("Upstream is unavailable") from exc
    except httpx.HTTPError as exc:
        raise UpstreamResponseError("Upstream returned a malformed response") from exc
