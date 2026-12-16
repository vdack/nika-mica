"""Shell equivalents of the host tools used in the diagnosis interface experiment."""

from nika.run_config.schema import AgentSettings
from nika.service.shell import curl_web_test_command


PING = "ping -c {count} {target}"
INTERFACES = "ip -br addr"
ROUTES = "ip route show"
ROUTE_GET = "ip route get {target}"
NEIGHBORS = "ip neigh show"

COMMAND_REFERENCE = {
    "ping_target": f"{PING} (IP or hostname, count 1–20, default 4; set timeout to count + 12 seconds)",
    "show_interfaces": f"{INTERFACES} (interface states and addresses)",
    "show_routes": f"{ROUTES} (IPv4 main routing table)",
    "ip_route_get": f"{ROUTE_GET} (route selected for an IPv4 destination)",
    "show_neighbors": f"{NEIGHBORS} (neighbor addresses and reachability states)",
    "curl_web_test": (
        f"{curl_web_test_command('{url}')} "
        "(repeat on the same node, default 5 requests; omit --compressed for uncompressed "
        "requests; set exec_shell timeout to --max-time + 5 seconds per request)"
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
