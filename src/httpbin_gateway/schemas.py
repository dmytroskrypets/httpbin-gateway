"""Response models of the gateway's public API."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue


class PatchedGetResponse(BaseModel):
    """httpbin's ``/get`` payload, passed through unchanged, plus ``patched: true``."""

    model_config = ConfigDict(extra="allow")

    args: dict[str, Any]
    headers: dict[str, Any]
    origin: str
    url: str
    patched: Literal[True] = True


class PostEchoResponse(BaseModel):
    """What httpbin's ``/post`` echoed back about the request the gateway sent."""

    model_config = ConfigDict(validate_by_alias=True, validate_by_name=True)

    form: JsonValue = Field(
        validation_alias="json",
        description="The JSON body the gateway forwarded, as echoed back by the upstream.",
    )
    origin: str


class ErrorResponse(BaseModel):
    detail: str
