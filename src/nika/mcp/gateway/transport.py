"""Graceful GET-stream cleanup for the pinned MCP 1.28.0 transport."""

from mcp.server import streamable_http_manager
from mcp.server.streamable_http import GET_STREAM_KEY, StreamableHTTPServerTransport
from mcp.types import RequestId


class GatewayHTTPTransport(StreamableHTTPServerTransport):
    async def _clean_up_memory_streams(self, request_id: RequestId) -> None:
        if request_id == GET_STREAM_KEY and self.is_terminated:
            streams = self._request_streams.pop(request_id, None)
            if streams is not None:
                # The SSE writer owns the receive end in an async context.
                # Closing only the send end wakes it with EndOfStream, letting
                # it finish and release the receiver itself. Closing both ends
                # here raises ClosedResourceError in AnyIO 4.16's waiting reader.
                await streams[0].aclose()
            return
        await super()._clean_up_memory_streams(request_id)


def install_gateway_transport() -> None:
    """Use the corrected transport for FastMCP's HTTP session managers.

    MCP 1.28.0 has no transport-factory hook. Repeated installation assigns the
    same class; remove this override once the pinned SDK fixes GET teardown.
    """
    streamable_http_manager.StreamableHTTPServerTransport = GatewayHTTPTransport
