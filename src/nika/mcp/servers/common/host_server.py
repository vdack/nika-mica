import re
from ipaddress import IPv4Address
from typing import Annotated

from pydantic import Field
from mcp.server.fastmcp import FastMCP

from nika.mcp.diagnosis import PING, INTERFACES, ROUTES, ROUTE_GET, NEIGHBORS
from nika.service.shell import ping_exec_timeout
from nika.mcp.session_context import get_lab_api, get_lab_runtime
from nika.utils.errors import safe_tool

mcp = FastMCP(
    name="kathara_base_mcp_server", host="127.0.0.1", port=8000, log_level="INFO"
)


@safe_tool
@mcp.tool()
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
@mcp.tool()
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
@mcp.tool()
def show_interfaces(host_name: str) -> str:
    """List interface states and addresses on a lab node."""
    return get_lab_api().exec_cmd(host_name, INTERFACES)


@safe_tool
@mcp.tool()
def show_routes(host_name: str) -> str:
    """Show the IPv4 main routing table on a lab node."""
    return get_lab_api().exec_cmd(host_name, ROUTES)


@safe_tool
@mcp.tool()
def ip_route_get(host_name: str, target: IPv4Address) -> str:
    """Show the route a lab node selects for an IPv4 destination."""
    return get_lab_api().exec_cmd(host_name, ROUTE_GET.format(target=target))


@safe_tool
@mcp.tool()
def show_neighbors(host_name: str) -> str:
    """List a lab node's neighbor cache with link-layer addresses and reachability states."""
    return get_lab_api().exec_cmd(host_name, NEIGHBORS)


if __name__ == "__main__":
    mcp.run(transport="stdio")
