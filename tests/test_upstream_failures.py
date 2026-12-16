from collections.abc import Callable

import httpx
import pytest

from tests.conftest import ClientFactory

ENDPOINTS = [
    ("GET", "/get"),
    ("POST", "/post"),
    ("GET", "/html"),
    ("GET", "/stream/16"),
]


def raising(exc_type: Callable[..., httpx.HTTPError]) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc_type("boom", request=request)

    return handler


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
@pytest.mark.parametrize(
    ("handler", "status", "detail"),
    [
        pytest.param(raising(httpx.ConnectError), 502, "Upstream is unavailable", id="refused"),
        pytest.param(
            raising(httpx.ConnectTimeout), 504, "Upstream did not respond in time", id="timeout"
        ),
        pytest.param(
            raising(httpx.PoolTimeout), 503, "Gateway is at capacity, retry later", id="pool"
        ),
        pytest.param(
            raising(httpx.RemoteProtocolError), 502, "Upstream is unavailable", id="protocol"
        ),
        pytest.param(
            lambda _: httpx.Response(503, text="down"),
            502,
            "Upstream responded with HTTP 503",
            id="http-503",
        ),
        pytest.param(
            lambda _: httpx.Response(404),
            502,
            "Upstream responded with HTTP 404",
            id="http-404",
        ),
    ],
)
async def test_upstream_failure_maps_to_gateway_error(
    make_client: ClientFactory,
    method: str,
    path: str,
    handler: Callable[[httpx.Request], httpx.Response],
    status: int,
    detail: str,
) -> None:
    client = await make_client(handler)

    response = await client.request(method, path, json={} if method == "POST" else None)

    assert response.status_code == status
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"detail": detail}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/get", b"<html>not json</html>"),
        ("/get", b'{"args": {}}'),
        ("/get", b"[]"),
        ("/post", b'{"json": {}}'),
    ],
)
async def test_unusable_upstream_payload_maps_to_502(
    make_client: ClientFactory, path: str, body: bytes
) -> None:
    client = await make_client(lambda _: httpx.Response(200, content=body))

    if path == "/post":
        response = await client.post(path, json={})
    else:
        response = await client.get(path)

    assert response.status_code == 502
    assert response.json() == {"detail": "Upstream returned an unexpected payload"}
