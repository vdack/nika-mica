"""Agent-visible MCP tool catalog after command aliases are consolidated."""

from __future__ import annotations

import pytest

from nika.mcp.diagnosis import COMMAND_REFERENCE
from nika.mcp.k8s.server import mcp as k8s_mcp
from nika.mcp.registry import select_diagnosis_servers
from nika.mcp.servers.common.host_server import mcp as host_mcp
from nika.mcp.servers.containerlab.srl_server import mcp as srl_mcp
from nika.mcp.servers.kathara.frr_server import mcp as frr_mcp
from nika.mcp.servers.kathara.iosxr_server import mcp as iosxr_mcp
from nika.mcp.servers.kathara.routeros_server import mcp as routeros_mcp
from nika.mcp.servers.kathara.sdn_server import mcp as sdn_mcp

pytestmark = pytest.mark.contract


@pytest.mark.asyncio
async def test_generic_and_specialized_tool_catalog() -> None:
    expected = (
        (
            host_mcp,
            {
                "exec_shell",
                "curl_web_test",
                "iperf_test",
                "active_tcp_probe",
                "ping_target",
                "show_interfaces",
                "dns_compare",
                "service_status",
                "routing_neighbors",
                "dhcp_status",
                "link_stats",
                "show_routes",
                "ip_route_get",
                "show_neighbors",
            },
        ),
        (k8s_mcp, {"k8s_list_events"}),
        (frr_mcp, {"frr_get_rpki_status"}),
        (iosxr_mcp, {"iosxr_exec"}),
        (routeros_mcp, {"routeros_exec"}),
        (srl_mcp, {"srl_exec_cli"}),
        (sdn_mcp, {"sdn_onos_rest"}),
    )
    for server, names in expected:
        tools = await server.list_tools()
        assert {tool.name for tool in tools} == names
    host_tools = {tool.name: tool for tool in await host_mcp.list_tools()}
    for name, description in COMMAND_REFERENCE.items():
        assert host_tools[name].description == description


def test_frr_server_only_selected_for_rpki() -> None:
    assert "kathara_frr_mcp_server" not in select_diagnosis_servers(
        "simple_bgp", backend="kathara"
    )
    assert "kathara_frr_mcp_server" in select_diagnosis_servers(
        "isp_abilene_ebgp_rpki", backend="kathara"
    )
