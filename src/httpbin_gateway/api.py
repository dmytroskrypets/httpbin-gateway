"""HTTP endpoints of the gateway."""

from typing import Annotated, Any, Final

from fastapi import APIRouter, Body, Depends, Path, Request
from fastapi.responses import HTMLResponse
from pydantic import JsonValue

from httpbin_gateway.schemas import ErrorResponse, PatchedGetResponse, PostEchoResponse
from httpbin_gateway.streaming import UpstreamStreamResponse
from httpbin_gateway.transforms import mark_so
from httpbin_gateway.upstream import HttpbinClient

# httpbin silently caps /stream-bytes at 100 KiB; reject larger requests explicitly.
MAX_STREAM_BYTES: Final = 100 * 1024

UPSTREAM_ERRORS: Final[dict[int | str, dict[str, Any]]] = {
    502: {"model": ErrorResponse, "description": "Upstream unavailable or failed"},
    503: {"model": ErrorResponse, "description": "Gateway connection pool exhausted"},
    504: {"model": ErrorResponse, "description": "Upstream timed out"},
}

router = APIRouter(responses=UPSTREAM_ERRORS)


def get_httpbin(request: Request) -> HttpbinClient:
    client: HttpbinClient = request.app.state.httpbin
    return client


Httpbin = Annotated[HttpbinClient, Depends(get_httpbin)]


@router.get("/get", summary="Proxy GET /get and mark the payload as patched")
async def get_json(request: Request, httpbin: Httpbin) -> PatchedGetResponse:
    return await httpbin.fetch_model(
        PatchedGetResponse, "GET", "/get", params=tuple(request.query_params.multi_items())
    )


@router.post(
    "/post",
    responses={413: {"model": ErrorResponse, "description": "Request body too large"}},
    summary="Forward a JSON body to POST /post and return its echo",
)
async def post_json(payload: Annotated[JsonValue, Body()], httpbin: Httpbin) -> PostEchoResponse:
    return await httpbin.fetch_model(PostEchoResponse, "POST", "/post", json=payload)


@router.get(
    "/html",
    response_class=HTMLResponse,
    summary="Fetch /html with every word “so” replaced by “#so#”",
)
async def get_html(httpbin: Httpbin) -> HTMLResponse:
    return HTMLResponse(mark_so(await httpbin.fetch_text("/html")))


@router.get(
    "/stream/{n}",
    response_class=UpstreamStreamResponse,
    # Explicit: FastAPI cannot infer it from a response class without a status_code argument.
    status_code=200,
    responses={200: {"content": {"application/octet-stream": {}}}},
    summary="Stream n random bytes from /stream-bytes/{n} without buffering",
)
async def stream_bytes(
    n: Annotated[int, Path(ge=0, le=MAX_STREAM_BYTES)], httpbin: Httpbin
) -> UpstreamStreamResponse:
    return UpstreamStreamResponse(await httpbin.open_stream(f"/stream-bytes/{n}"))


@router.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
