"""Report empty API responses to MCP clients as tool errors."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from mcp.types import TextContent

if TYPE_CHECKING:
    import mcp.types as mt
    from fastmcp.server.middleware import CallNext, MiddlewareContext
    from fastmcp.tools.base import ToolResult


class EmptyResultMiddleware(Middleware):
    """Raise a ``ToolError`` when a JSON route tool gets an empty response body.

    The OpenBB API answers ``204 No Content`` when a provider has no data for the
    request. The route's tool declares an output schema, so an empty body would
    otherwise reach the client as a successful result with no structured content.
    """

    def __init__(self, tool_names: set[str]):
        """Initialize with the names of the route tools that declare an output schema."""
        self.tool_names = tool_names

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        """Return the tool result, or raise when a JSON route tool returned nothing."""
        result = await call_next(context)
        name = context.message.name
        if name not in self.tool_names or result.structured_content is not None:
            return result
        text = "".join(
            block.text for block in result.content if isinstance(block, TextContent)
        )
        if text.strip():
            return result
        raise ToolError(
            f"{name} returned no data for these arguments: the response body was"
            " empty (the OpenBB API answers 204 No Content when a provider has no"
            " data)."
        )
