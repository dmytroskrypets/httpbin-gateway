import json
from collections.abc import AsyncIterator

import httpx
import pytest

from tests.conftest import ClientFactory


async def test_get_forwards_query_and_adds_patched(make_client: ClientFactory) -> None:
    seen: list[httpx.Request] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200,
            json={
                "args": {"foo": "bar", "tag": ["a", "b"]},
                "headers": {"Host": "upstream.test"},
                "origin": "10.0.0.1",
                "url": str(request.url),
            },
        )

    client = await make_client(upstream)
    response = await client.get("/get", params=[("foo", "bar"), ("tag", "a"), ("tag", "b")])

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert seen[0].url == "http://upstream.test/get?foo=bar&tag=a&tag=b"
    assert response.json() == {
        "args": {"foo": "bar", "tag": ["a", "b"]},
        "headers": {"Host": "upstream.test"},
        "origin": "10.0.0.1",
        "url": "http://upstream.test/get?foo=bar&tag=a&tag=b",
        "patched": True,
    }


async def test_get_keeps_unknown_upstream_fields(make_client: ClientFactory) -> None:
    payload = {"args": {}, "headers": {}, "origin": "1.1.1.1", "url": "u", "extra": [1]}
    client = await make_client(lambda _: httpx.Response(200, json=payload))

    response = await client.get("/get")

    assert response.json() == {**payload, "patched": True}


@pytest.mark.parametrize("body", [{"a": 1, "nested": {"b": [1, 2]}}, [1, "two"], "text", 42])
async def test_post_forwards_json_and_returns_form_and_origin(
    make_client: ClientFactory, body: object
) -> None:
    seen: list[httpx.Request] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        echoed = json.loads(request.content)
        return httpx.Response(
            200,
            json={"json": echoed, "form": {}, "data": "...", "origin": "10.0.0.1", "url": "u"},
        )

    client = await make_client(upstream)
    response = await client.post("/post", json=body)

    assert response.status_code == 200
    assert seen[0].headers["content-type"] == "application/json"
    assert response.json() == {"form": body, "origin": "10.0.0.1"}


async def test_post_rejects_invalid_json(make_client: ClientFactory) -> None:
    client = await make_client(lambda _: pytest.fail("upstream must not be called"))

    response = await client.post(
        "/post", content=b"{not json", headers={"content-type": "application/json"}
    )

    assert response.status_code == 422


async def test_html_marks_so_and_returns_html(make_client: ClientFactory) -> None:
    page = "<html><body><p>So it was so, and also so-so.</p></body></html>"
    client = await make_client(
        lambda _: httpx.Response(200, text=page, headers={"content-type": "text/html"})
    )

    response = await client.get("/html")

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.text == (
        "<html><body><p>#So# it was #so#, and also #so#-#so#.</p></body></html>"
    )


@pytest.mark.parametrize("n", [-1, 100 * 1024 + 1])
async def test_stream_rejects_out_of_range_n(make_client: ClientFactory, n: int) -> None:
    client = await make_client(lambda _: pytest.fail("upstream must not be called"))

    response = await client.get(f"/stream/{n}")

    assert response.status_code == 422


async def test_stream_relays_bytes_and_content_type(make_client: ClientFactory) -> None:
    payload = bytes(range(256)) * 4
    seen: list[httpx.Request] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, content=payload, headers={"content-type": "application/octet-stream"}
        )

    client = await make_client(upstream)
    response = await client.get(f"/stream/{len(payload)}")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/octet-stream"
    assert seen[0].url.path == f"/stream-bytes/{len(payload)}"
    assert response.content == payload


@pytest.mark.parametrize("chunked", [False, True], ids=["content-length", "chunked"])
async def test_post_rejects_oversized_body_without_calling_upstream(
    make_client: ClientFactory, chunked: bool
) -> None:
    client = await make_client(lambda _: pytest.fail("upstream must not be called"))
    body = b'"' + b"x" * (1024 * 1024) + b'"'

    async def chunks() -> AsyncIterator[bytes]:
        for start in range(0, len(body), 64 * 1024):
            yield body[start : start + 64 * 1024]

    response = await client.post(
        "/post",
        content=chunks() if chunked else body,
        headers={"content-type": "application/json"},
    )

    # A declared Content-Length is rejected up front by Starlette with a plain-text
    # body; a chunked body is cut off mid-read and goes through the JSON error path.
    assert response.status_code == 413
    assert "Content Too Large" in response.text


async def test_openapi_schema_documents_every_endpoint(make_client: ClientFactory) -> None:
    client = await make_client(lambda _: pytest.fail("upstream must not be called"))

    response = await client.get("/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert set(paths) == {"/get", "/post", "/html", "/stream/{n}"}
    assert "application/octet-stream" in paths["/stream/{n}"]["get"]["responses"]["200"]["content"]
