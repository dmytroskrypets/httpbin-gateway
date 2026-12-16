"""Streaming behaviour, observed at the ASGI message level.

An HTTP test client would buffer the response and hide exactly what these
tests check: when each chunk leaves the gateway, and what happens to the
upstream connection when either side goes away.
"""

import asyncio
import logging
from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI
from starlette.types import Message, Scope

from tests.conftest import AppFactory

TIMEOUT = 2.0
SPEC_VERSIONS = ["2.3", "2.4"]  # Starlette detects disconnects differently in each.


class GatedStream(httpx.AsyncByteStream):
    """An upstream body that sends ``head``, then holds ``tail`` until released."""

    def __init__(self, head: bytes, tail: bytes, *, fail: bool = False) -> None:
        self.head, self.tail, self.fail = head, tail, fail
        self.release = asyncio.Event()
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self.head
        if self.fail:
            raise httpx.ReadError("upstream dropped the connection")
        await self.release.wait()
        yield self.tail

    async def aclose(self) -> None:
        self.closed = True


def http_scope(path: str, spec_version: str) -> Scope:
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"gateway.test")],
        "client": ("127.0.0.1", 50000),
        "server": ("gateway.test", 80),
    }


async def serve_stream(make_app: AppFactory, stream: GatedStream) -> FastAPI:
    return await make_app(
        lambda _: httpx.Response(
            200, stream=stream, headers={"content-type": "application/octet-stream"}
        )
    )


async def never_disconnects() -> Message:
    await asyncio.Event().wait()
    raise AssertionError("unreachable")


@pytest.mark.parametrize("spec_version", SPEC_VERSIONS)
async def test_client_gets_bytes_before_upstream_finishes(
    make_app: AppFactory, spec_version: str
) -> None:
    stream = GatedStream(b"head", b"tail")
    app = await serve_stream(make_app, stream)
    sent: asyncio.Queue[Message] = asyncio.Queue()

    task = asyncio.create_task(
        app(http_scope("/stream/8", spec_version), never_disconnects, sent.put)
    )

    start = await asyncio.wait_for(sent.get(), TIMEOUT)
    assert start["type"] == "http.response.start"
    assert start["status"] == 200
    assert (b"content-type", b"application/octet-stream") in start["headers"]

    first = await asyncio.wait_for(sent.get(), TIMEOUT)
    assert (first["body"], first["more_body"]) == (b"head", True)
    assert not stream.release.is_set()  # The upstream is still holding the rest.

    stream.release.set()
    await asyncio.wait_for(task, TIMEOUT)

    rest = [sent.get_nowait() for _ in range(sent.qsize())]
    assert b"".join(message["body"] for message in rest) == b"tail"
    assert rest[-1]["more_body"] is False
    assert stream.closed


async def test_disconnect_reported_by_send_closes_upstream(
    make_app: AppFactory, caplog: pytest.LogCaptureFixture
) -> None:
    """ASGI >= 2.4: the server tells the app by raising from ``send``."""
    caplog.set_level(logging.INFO, logger="httpbin_gateway")
    stream = GatedStream(b"head", b"tail")
    app = await serve_stream(make_app, stream)

    async def send(message: Message) -> None:
        if message["type"] == "http.response.body":
            raise OSError("client went away")

    await asyncio.wait_for(
        app(http_scope("/stream/8", "2.4"), never_disconnects, send),
        TIMEOUT,
    )

    assert stream.closed
    assert "Client disconnected" in caplog.text


async def test_disconnect_reported_by_receive_closes_upstream(
    make_app: AppFactory, caplog: pytest.LogCaptureFixture
) -> None:
    """ASGI < 2.4: the server tells the app with an ``http.disconnect`` message."""
    caplog.set_level(logging.INFO, logger="httpbin_gateway")
    stream = GatedStream(b"head", b"tail")
    app = await serve_stream(make_app, stream)
    gone = asyncio.Event()

    async def send(message: Message) -> None:
        if message["type"] == "http.response.body":
            gone.set()

    async def receive() -> Message:
        await gone.wait()
        return {"type": "http.disconnect"}

    await asyncio.wait_for(
        app(http_scope("/stream/8", "2.3"), receive, send),
        TIMEOUT,
    )

    assert stream.closed
    assert "Client disconnected" in caplog.text


@pytest.mark.parametrize("spec_version", SPEC_VERSIONS)
async def test_upstream_breaking_mid_stream_leaves_response_incomplete(
    make_app: AppFactory, caplog: pytest.LogCaptureFixture, spec_version: str
) -> None:
    stream = GatedStream(b"head", b"tail", fail=True)
    app = await serve_stream(make_app, stream)
    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    await asyncio.wait_for(
        app(http_scope("/stream/8", spec_version), never_disconnects, send),
        TIMEOUT,
    )

    # Without the final ``more_body: False`` the server drops the connection,
    # so the client sees a truncated body rather than a complete short one.
    assert [m.get("more_body") for m in sent if m["type"] == "http.response.body"] == [True]
    assert stream.closed
    assert "broke after 4 bytes" in caplog.text
