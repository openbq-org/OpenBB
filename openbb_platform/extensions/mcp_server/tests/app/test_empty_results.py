"""Tests for ``openbb_mcp_server.app.empty_results``."""

import json

import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from fastmcp import Client
from openbb_core.api.exception_handlers import ExceptionHandlers
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import BaseModel

from openbb_mcp_server.app.app import create_mcp_server
from openbb_mcp_server.models.settings import MCPSettings


class Row(BaseModel):
    """One row."""

    close: float


class Rows(BaseModel):
    """An OBBject-like response."""

    results: list[Row]


def _api() -> FastAPI:
    """Return an app wired with the OpenBB API's own exception handlers."""
    api = FastAPI()
    api.add_exception_handler(EmptyDataError, ExceptionHandlers.empty_data)  # ty: ignore[invalid-argument-type]
    api.add_exception_handler(OpenBBError, ExceptionHandlers.openbb)  # ty: ignore[invalid-argument-type]

    @api.get("/api/v1/demo/nothing")
    async def nothing(symbol: str = "AAPL") -> Rows:
        """Raise the error a provider raises when it has no data."""
        raise EmptyDataError(f"No data for {symbol}.")

    @api.get("/api/v1/demo/prices")
    async def prices(symbol: str = "AAPL") -> Rows:
        """Return one row."""
        return Rows(results=[Row(close=1.0)])

    @api.get("/api/v1/demo/none")
    async def none(symbol: str = "AAPL") -> Rows:
        """Return an empty list of rows."""
        return Rows(results=[])

    @api.get("/api/v1/demo/broken")
    async def broken(symbol: str = "AAPL") -> Rows:
        """Raise an OpenBBError."""
        raise OpenBBError("provider is down")

    @api.get("/api/v1/demo/garbled", response_model=Rows)
    async def garbled():
        """Return a non-JSON body from a route that declares JSON."""
        return PlainTextResponse("not json")

    @api.get("/api/v1/demo/blank", response_class=PlainTextResponse)
    async def blank() -> str:
        """Return an empty text body from a tool without an output schema."""
        return ""

    return api


def _server(*, discovery: bool = False):
    return create_mcp_server(
        MCPSettings(
            api_prefix="/api/v1",
            enable_tool_discovery=discovery,
            default_skills_dir=None,
            enable_cli_tools=False,
        ),
        _api(),
    )


def _text(result) -> str:
    return "".join(block.text for block in result.content)


class TestEmptyResults:
    """An empty API response is reported to the agent as an error."""

    @pytest.mark.asyncio
    async def test_no_content_response_is_a_tool_error(self):
        """A 204 from a tool that declares an output schema is an error that says so."""
        async with Client(_server()) as client:
            tools = {tool.name: tool for tool in await client.list_tools()}
            result = await client.call_tool(
                "demo_nothing", {"symbol": "ZZZ"}, raise_on_error=False
            )
        assert tools["demo_nothing"].output_schema is not None
        assert result.is_error is True
        assert result.structured_content is None
        assert "demo_nothing returned no data" in _text(result)
        assert "204" in _text(result)

    @pytest.mark.asyncio
    async def test_pipeline_step_with_no_content_fails(self):
        """A pipeline does not pass an empty string to later steps as the step's output."""
        steps = [
            {"id": "prices", "tool": "demo_nothing", "arguments": {"symbol": "ZZZ"}}
        ]
        async with Client(_server()) as client:
            result = await client.call_tool(
                "run_pipeline", {"steps": steps}, raise_on_error=False
            )
        assert result.is_error is True
        assert "Step 'prices' (demo_nothing) failed" in _text(result)
        assert "returned no data" in _text(result)

    @pytest.mark.asyncio
    async def test_discovery_call_tool_with_no_content_fails(self):
        """The discovery ``call_tool`` proxy reports the same error."""
        async with Client(_server(discovery=True)) as client:
            result = await client.call_tool(
                "call_tool",
                {"name": "demo_nothing", "arguments": {"symbol": "ZZZ"}},
                raise_on_error=False,
            )
        assert result.is_error is True
        assert "demo_nothing returned no data" in _text(result)

    @pytest.mark.asyncio
    async def test_other_results_are_unchanged(self):
        """Rows, an explicit empty list, errors and schema-less text keep their behaviour."""
        async with Client(_server()) as client:
            rows = await client.call_tool("demo_prices", {})
            empty = await client.call_tool("demo_none", {})
            broken = await client.call_tool("demo_broken", {}, raise_on_error=False)
            blank = await client.call_tool("demo_blank", {})
        assert rows.structured_content == {"results": [{"close": 1.0}]}
        assert empty.is_error is False
        assert empty.structured_content == {"results": []}
        assert json.loads(_text(empty)) == {"results": []}
        assert broken.is_error is True
        assert "provider is down" in _text(broken)
        assert "returned no data" not in _text(broken)
        assert blank.is_error is False
        assert _text(blank) == ""

    @pytest.mark.asyncio
    async def test_non_json_text_is_not_reported_as_empty(self):
        """A non-empty body that is not JSON passes through with its text intact."""
        result = await _server().call_tool("demo_garbled", {})
        assert result.structured_content is None
        assert _text(result) == "not json"
