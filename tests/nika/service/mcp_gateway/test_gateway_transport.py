"""Real MCP tool sessions close cleanly while unexpected stream errors stay visible."""

from __future__ import annotations

import asyncio
import logging

import anyio
import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.streamable_http import GET_STREAM_KEY

from nika.mcp.gateway import lifecycle as life
from nika.mcp.gateway.session_registry import register_session, unregister_session
from nika.mcp.servers.common.pingmesh_server import mcp as pingmesh_mcp

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("mode", ["sequential", "concurrent", "unexpected_close"])
def test_mcp_tool_session_stream_lifecycle(caplog, mode) -> None:
    """Short-lived tool sessions must drain their GET streams on DELETE."""
    caplog.set_level(logging.ERROR, logger="mcp.server.streamable_http")

    async def probe() -> str:
        if mode == "unexpected_close":
            context = pingmesh_mcp.get_context()
            transport_id = context.request_context.request.headers["mcp-session-id"]
            transport = pingmesh_mcp.session_manager._server_instances[transport_id]
            assert not transport.is_terminated
            await transport._request_streams[GET_STREAM_KEY][1].aclose()
        return "pong"

    pingmesh_mcp.add_tool(probe, name="nika_test_close_probe")
    manager = None
    sid = "gateway-lifecycle-close"
    register_session(sid, access_policy={"tools": ["*"], "node_roles": ["*"]})
    try:
        manager = life.start_gateway(host="127.0.0.1", port=0)
        thread = manager._thread

        async def exercise() -> None:
            headers = {
                "NIKA-Session-Id": sid,
            }
            async with httpx.AsyncClient(headers=headers, timeout=10) as client:

                async def call() -> None:
                    async with streamable_http_client(
                        manager.base_url + "/mcp/pingmesh_mcp_server/mcp",
                        http_client=client,
                    ) as (read, write, _):
                        async with ClientSession(read, write) as session:
                            await session.initialize()
                            result = await session.call_tool("nika_test_close_probe")
                            assert not result.isError
                            assert result.content[0].text == "pong"

                if mode == "concurrent":
                    await asyncio.gather(*(call() for _ in range(3)))
                else:
                    for _ in range(1 if mode == "unexpected_close" else 3):
                        await call()

        asyncio.run(exercise())
    finally:
        if manager is not None:
            life._shutdown_manager(manager)
        unregister_session(sid)
        pingmesh_mcp.remove_tool("nika_test_close_probe")
    assert thread is not None and not thread.is_alive()
    assert manager not in life._live_managers
    errors = [
        record
        for record in caplog.records
        if record.name == "mcp.server.streamable_http"
        and record.levelno >= logging.ERROR
    ]
    if mode == "unexpected_close":
        assert len(errors) == 1
        assert errors[0].getMessage() == "Error in standalone SSE writer"
        assert isinstance(errors[0].exc_info[1], anyio.ClosedResourceError)
    else:
        assert errors == []
