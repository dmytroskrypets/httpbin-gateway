"""Relaying an upstream body to the client without buffering it."""

import logging
from collections.abc import AsyncGenerator

import httpx
from starlette.requests import ClientDisconnect
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

logger = logging.getLogger(__name__)


class UpstreamStreamResponse(StreamingResponse):
    """Forward an open upstream response chunk by chunk.

    The upstream connection is released however the stream ends. Starlette
    reports a client that went away in one of two ways, depending on the ASGI
    spec version the server speaks: by cancelling the stream (< 2.4), or by
    ``send`` raising ``OSError``, re-raised as ``ClientDisconnect`` (>= 2.4).
    In the second case it never closes the body iterator, so the upstream
    response would stay open until garbage collection. Closing both here,
    in ``finally``, covers either path.
    """

    def __init__(self, upstream: httpx.Response) -> None:
        self._upstream = upstream
        self._relayed_bytes = 0
        self._finished = False
        self._body = self._relay()
        super().__init__(
            self._body,
            status_code=upstream.status_code,
            media_type=upstream.headers.get("content-type", "application/octet-stream"),
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        except ClientDisconnect:
            pass  # Nobody is left to answer; the outcome is logged below.
        except httpx.HTTPError as exc:
            # The status line is already sent, so a 502 is no longer possible.
            # Returning without the final chunk makes the server drop the
            # connection, and the client sees a truncated body, not a short one.
            logger.warning(
                "Upstream stream %s broke after %d bytes: %r",
                self._upstream.url,
                self._relayed_bytes,
                exc,
            )
            return
        finally:
            await self._body.aclose()
            await self._upstream.aclose()

        if not self._finished:
            logger.info(
                "Client disconnected from %s after %d bytes; upstream stream closed",
                self._upstream.url,
                self._relayed_bytes,
            )

    async def _relay(self) -> AsyncGenerator[bytes]:
        async for chunk in self._upstream.aiter_bytes():
            self._relayed_bytes += len(chunk)
            yield chunk
        self._finished = True
