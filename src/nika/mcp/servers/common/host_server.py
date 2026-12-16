import re
from ipaddress import IPv4Address
from typing import Annotated, Literal

from pydantic import Field
from mcp.server.fastmcp import FastMCP

from nika.mcp.diagnosis import COMMAND_REFERENCE, PING, ROUTES, ROUTE_GET, NEIGHBORS
from nika.service.shell import ping_exec_timeout
from nika.mcp.session_context import get_lab_api, get_lab_runtime
from nika.utils.errors import safe_tool

mcp = FastMCP(
    name="kathara_base_mcp_server", host="127.0.0.1", port=8000, log_level="INFO"
)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["curl_web_test"])
def curl_web_test(
    host_name: str,
    url: str,
    times: Annotated[int, Field(ge=1)] = 5,
    compressed: bool = True,
    timeout: Annotated[int, Field(ge=1)] = 10,
) -> str:
    """Fetch a URL repeatedly with a per-request timeout in seconds.

    Request compression by default. Set compressed=false to compare uncompressed
    transfers. Return phase timings, HTTP status, Content-Encoding (blank if absent),
    downloaded bytes and curl exit code for each request.
    """
    return get_lab_api().curl_web_test(
        host_name=host_name,
        url=url,
        times=times,
        compressed=compressed,
        timeout=timeout,
    )


@safe_tool
@mcp.tool()
def iperf_test(
    client_host_name: str,
    server_host_name: str,
    duration: int = 10,
    client_args: str = "",
    server_args: str = "",
) -> str:
    """Run an iperf test between two lab hosts."""
    return get_lab_api().iperf_test(
        client_host_name=client_host_name,
        server_host_name=server_host_name,
        duration=duration,
        client_args=client_args,
        server_args=server_args,
    )


@safe_tool
@mcp.tool()
def active_tcp_probe(
    source: str,
    destination: str,
    source_port: int,
    destination_port: int,
    payload_seed: int,
    payload_size: int = 256,
    packets: int = 32,
) -> dict:
    """Send deterministic TCP payload probes over a chosen 5-tuple.

    Change endpoints or ports to exercise a different ECMP path. Reports
    endpoint observations only; does not infer intermediate nodes.
    """
    from nika.traffic.active_probe import run_active_tcp_probe

    return run_active_tcp_probe(
        get_lab_runtime(),
        source=source,
        destination=destination,
        source_port=source_port,
        destination_port=destination_port,
        payload_seed=payload_seed,
        payload_size=payload_size,
        packets=packets,
    )


@safe_tool
@mcp.tool()
def exec_shell(host_name: str, command: str, timeout: float = 10) -> str:
    """Execute a shell command on a lab node, with an optional timeout in seconds."""
    return get_lab_api().exec_cmd(host_name, command, timeout=timeout)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["ping_target"])
def ping_target(
    host_name: str, target: str, count: Annotated[int, Field(ge=1, le=20)] = 4
) -> str:
    """Ping an IP address or hostname from a lab node and return packet and RTT statistics."""
    if not re.fullmatch(r"[A-Za-z0-9:][A-Za-z0-9.:%_-]*", target):
        raise ValueError("target must be an IP address or hostname")
    return get_lab_api().exec_cmd(
        host_name,
        PING.format(count=count, target=target),
        timeout=ping_exec_timeout(count),
    )


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["show_interfaces"])
def show_interfaces(
    host_name: str, interface: str | None = None, detail: bool = False
) -> str:
    """List interface state, carrier, MTU and address facts on a lab node."""
    return get_lab_api().show_interfaces(host_name, interface, detail)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["dns_compare"])
def dns_compare(
    host_name: str,
    name: str,
    server: str | None = None,
    qtype: str = "A",
) -> str:
    """Compare the node's configured DNS path with an explicitly selected server."""
    return get_lab_api().dns_compare(host_name, name, server, qtype)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["service_status"])
def service_status(
    host_name: str,
    service: str,
    port: Annotated[int | None, Field(ge=1, le=65535)] = None,
    transport: Literal["tcp", "udp"] | None = None,
) -> str:
    """Report process visibility and matching local listeners without changing state."""
    return get_lab_api().service_status(host_name, service, port, transport)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["routing_neighbors"])
def routing_neighbors(
    host_name: str,
    protocol: Literal["bgp", "ospf"],
    peer: str | None = None,
) -> str:
    """Report BGP or OSPF daemon and neighbor/session facts."""
    return get_lab_api().routing_neighbors(host_name, protocol, peer)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["dhcp_status"])
def dhcp_status(
    host_name: str,
    interface: str | None = None,
    role: Literal["client", "relay", "server"] = "client",
) -> str:
    """Report read-only DHCP client, relay or server evidence."""
    return get_lab_api().dhcp_status(host_name, interface, role)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["link_stats"])
def link_stats(
    host_name: str,
    interface: str,
    interval: Annotated[float | None, Field(gt=0, le=10)] = None,
) -> str:
    """Report link counters, carrier, speed and queue facts, optionally as a delta."""
    return get_lab_api().link_stats(host_name, interface, interval)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["show_routes"])
def show_routes(host_name: str) -> str:
    """Show the IPv4 main routing table on a lab node."""
    return get_lab_api().exec_cmd(host_name, ROUTES)


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["ip_route_get"])
def ip_route_get(host_name: str, target: IPv4Address) -> str:
    """Show the route a lab node selects for an IPv4 destination."""
    return get_lab_api().exec_cmd(host_name, ROUTE_GET.format(target=target))


@safe_tool
@mcp.tool(description=COMMAND_REFERENCE["show_neighbors"])
def show_neighbors(host_name: str) -> str:
    """List a lab node's neighbor cache with link-layer addresses and reachability states."""
    return get_lab_api().exec_cmd(host_name, NEIGHBORS)


if __name__ == "__main__":
    mcp.run(transport="stdio")
