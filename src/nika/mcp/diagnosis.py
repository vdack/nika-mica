"""Shared descriptions and command references for generic diagnosis access."""

from nika.run_config.schema import AgentSettings
from nika.service.shell import curl_web_test_command

PING = "ping -c {count} {target}"
INTERFACES = "ip -j addr show [dev <interface>]"
ROUTES = "ip route show"
ROUTE_GET = "ip route get {target}"
NEIGHBORS = "ip neigh show"

# The same strings are used as MCP descriptions and as the CLI reference.  This
# keeps both strategies equally informed; only the invocation surface differs.
COMMAND_REFERENCE = {
    "ping_target": (
        f"{PING} (IP or hostname; count 1–20, default 4; allow about count + 12 seconds). "
        "Reports packet loss and RTT; a successful small ping does not rule out MTU or application failures."
    ),
    "show_interfaces": (
        f"{INTERFACES} (optional interface filter; add detail fields with the Tool's detail=true). "
        "Reports interface name, admin/oper state, carrier, MTU, IPv4/IPv6 prefixes and empty/unavailable status. "
        "Do not infer a peer from names, indexes or shared prefixes; detail may include MAC, master and raw link facts."
    ),
    "show_routes": (
        f"{ROUTES} (IPv4 main routing table). Reports visible routes and default gateway; absence of a route alone "
        "does not prove which peer failed. Use route get for the actual selected path."
    ),
    "ip_route_get": (
        f"{ROUTE_GET} (IPv4 destination). Reports the kernel-selected route, next hop and device for that destination; "
        "it is local forwarding evidence, not proof that the remote endpoint is reachable."
    ),
    "show_neighbors": (
        f"{NEIGHBORS} (neighbor cache). Reports visible addresses, link-layer addresses and reachability states; "
        "an empty or stale cache is not by itself proof of a link failure."
    ),
    "curl_web_test": (
        f"{curl_web_test_command('{url}')} (same URL and node for each repetition; Tool defaults to times=5, "
        "but use one request for an initial check and repeat only to test instability or distribution). "
        "Keep the full GET and certificate verification. Report phase timings, HTTP status, response encoding, "
        "downloaded bytes and curl exit code; a 200 with a failed transfer is still a failed transfer. "
        "Use compressed=false only as an explicit encoding comparison; set exec_shell timeout to per-request max-time + 5 seconds."
    ),
    "dns_compare": (
        "dig +time=2 +tries=1 +noall +comments +answer +stats -q <name> -t <qtype> "
        "and, when server is supplied, the same query with @<server>. Also read /etc/resolv.conf. "
        "Reports resolver configuration, default and explicit response status, answers and query timing. "
        "Distinguishes timeout, NXDOMAIN/no answer, server error and unavailable dig; explicit success does not prove the default path works."
    ),
    "service_status": (
        "ps -eo comm= plus ss -H -lntup, optionally filtered by service, port and tcp/udp transport. "
        "Reports process visibility and matching listener address/port/protocol separately. "
        "Process presence is not application health; missing tools, permissions or a service manager are unavailable evidence, not down."
    ),
    "routing_neighbors": (
        "vtysh -c 'show bgp summary json' or vtysh -c 'show ip ospf neighbor json', plus daemon visibility. "
        "For BGP reports peer, AS, session state and received/sent prefix counts; for OSPF reports neighbor ID, "
        "interface, state and area. Distinguishes command failure, no neighbors, filtered peer, unestablished session and zero prefixes."
    ),
    "dhcp_status": (
        "Read-only DHCP observation: client interface/address/default route/resolver plus dhclient lease records; "
        "relay process arguments and interfaces/targets; or server process, INTERFACESv4 and scoped dhcpd.conf ranges/options. "
        "Reports current facts separately from historical leases and never renews, changes or starts a service. "
        "Missing files/tools are unavailable evidence, not proof that DHCP is down."
    ),
    "link_stats": (
        "ip -j -s link show dev <interface>, ethtool <interface>, and tc qdisc/class statistics. "
        "Reports carrier, speed/units, cumulative RX/TX bytes/packets/errors/drops and visible queue/rate facts. "
        "With interval, takes two bounded samples and reports real elapsed time, deltas and counter reset/wrap; "
        "a single cumulative drop count does not prove a path bottleneck."
    ),
}


def diagnosis_interface(settings: AgentSettings) -> tuple[list[str], str]:
    """Tools and CLI reference derived from the selected role's diagnosis grant."""
    policy = settings.access.roles[settings.access.role]
    if "*" not in policy.tools and "exec_shell" not in policy.tools:
        raise ValueError(
            "agent.diagnosis_mode requires exec_shell in the diagnosis access policy"
        )
    allowed = {
        name: hint
        for name, hint in COMMAND_REFERENCE.items()
        if "*" in policy.tools or name in policy.tools
    }
    mode = settings.diagnosis_mode
    tools = ["exec_shell", *allowed] if mode == "tool" else ["exec_shell"]
    return tools, "\n".join(allowed.values()) if mode == "cli" else ""
