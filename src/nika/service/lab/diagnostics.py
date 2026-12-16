"""Read-only observations on one lab node, shared by the host MCP backends."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from ipaddress import ip_address, IPv4Network

from nika.service.shell import ExecFn

ADDRESSES = "ip -j addr show"
RESOLVER = "cat /etc/resolv.conf"
DIG = "dig +time=2 +tries=1 +noall +comments +answer +stats"
PROCESSES = "ps -eo comm="
LISTENERS = "ss -H -lntup"
FRR = {
    "bgp": "vtysh -c 'show bgp summary json'",
    "ospf": "vtysh -c 'show ip ospf neighbor json'",
}
LINK = "ip -j -s link show dev {interface}"
SPEED = "ethtool {interface}"
QUEUE = "tc -s qdisc show dev {interface}"
CLASSES = "tc -s class show dev {interface}"
DEFAULT_ROUTE = "ip -4 route show default"
LEASES = "/var/lib/dhcp/dhclient*.leases"
RELAY = "ps -ww -C dhcrelay -o args="
BINDINGS = "cat /etc/default/isc-dhcp-server"
DHCP_CONFIG = "cat /etc/dhcp/dhcpd.conf"


@dataclass(frozen=True)
class Observation:
    text: str
    status: int | None

    @property
    def error(self) -> str:
        if self.status == 0:
            return ""
        if self.text.startswith("[TIMEOUT]"):
            return "timeout"
        if "does not exist" in self.text or "Cannot find device" in self.text:
            return "interface_missing"
        if self.status == 127:
            return "command_missing"
        return "unavailable: " + (self.text[:150] or f"exit={self.status}")

    def records(self) -> list[dict]:
        try:
            data = json.loads(self.text)
        except ValueError:
            return []
        return (
            data
            if isinstance(data, list) and all(isinstance(x, dict) for x in data)
            else []
        )


def observe(
    run: ExecFn, host: str, *commands: str, timeout: float = 10
) -> list[Observation]:
    """One exec per group. Backends return text only, so carry each exit status in-band."""
    command = "\n".join(
        f"( {cmd} ) 2>&1; printf '\\n__nika_rc=%d\\n' \"$?\"" for cmd in commands
    )
    output = run(host, command, timeout=timeout)
    parts = re.split(r"(?m)^__nika_rc=(\d+)\r?$", output)
    if len(parts) != len(commands) * 2 + 1:
        reason = (
            "timeout" if output.startswith("[TIMEOUT]") else "incomplete command output"
        )
        return [Observation(reason, None)] * len(commands)
    return [
        Observation(parts[i].strip(), int(parts[i + 1]))
        for i in range(0, len(parts) - 1, 2)
    ]


def _device(interface: str | None) -> str:
    if interface is None:
        return ""
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,14}", interface):
        raise ValueError("expected a Linux interface name")
    return " dev " + interface


def _carrier(row: dict) -> str:
    flags = row.get("flags", [])
    if "LOWER_UP" in flags or row.get("carrier") == 1:
        return "up"
    if "NO-CARRIER" in flags or row.get("carrier") == 0:
        return "down"
    return "unknown"


def interfaces(host: str, result: Observation, detail: bool) -> str:
    rows = result.records()
    if result.error or not rows:
        return f"{host} interfaces={result.error or 'no usable interface data'}"
    lines = []
    for row in rows:
        admin = (
            ("up" if "UP" in row["flags"] else "down") if "flags" in row else "unknown"
        )
        addresses = ",".join(
            f"{a['local']}/{a.get('prefixlen', '?')}"
            for a in row.get("addr_info", [])
            if "local" in a
        )
        lines.append(
            f"{host} {row.get('ifname', '?')} admin={admin} oper={row.get('operstate', '?')} "
            f"carrier={_carrier(row)} mtu={row.get('mtu', '?')} addr={addresses or ('none' if row.get('addr_info') == [] else 'unknown')}"
        )
        if detail:
            lines.append(
                f"  mac={row.get('address', '?')} master={row.get('master', 'unreported')} "
                f"raw={json.dumps({k: row[k] for k in ('ifindex', 'ifname', 'flags', 'operstate', 'mtu', 'link_type', 'linkinfo') if k in row}, separators=(',', ':'))}"
            )
    return "\n".join(lines)


def show_interfaces(run: ExecFn, host: str, interface: str | None, detail: bool) -> str:
    command = ADDRESSES.replace(" -j ", " -j -d ") if detail else ADDRESSES
    (result,) = observe(run, host, command + _device(interface))
    return interfaces(host, result, detail)


def _resolver(result: Observation) -> str:
    entries = [
        line.split("#")[0].strip()
        for line in result.text.splitlines()
        if re.match(r"^\s*(nameserver|search|domain|options)\s", line)
    ]
    return "resolver=" + (result.error or " | ".join(entries) or "none")


def dns_answer(result: Observation) -> str:
    status = re.search(r"status: (\w+)", result.text)
    if not status:
        if re.search("timed out|timeout", result.text, re.I):
            return "timeout"
        return result.error or "unrecognized DNS reply"

    answers: list[str] = []
    in_answer_section = False
    for line in result.text.splitlines():
        if line.startswith(";; ANSWER SECTION:"):
            in_answer_section = True
            continue
        if in_answer_section:
            if not line.strip() or line.startswith(";;"):
                break
            answers.append(line.strip())
    stats = [
        line[3:]
        for line in result.text.splitlines()
        if line.startswith((";; SERVER:", ";; Query time:"))
    ]
    return (
        f"{status[1]} answer={' | '.join(answers) or 'none'} {' '.join(stats)}".strip()
    )


def dns_compare(
    run: ExecFn, host: str, name: str, server: str | None, qtype: str
) -> str:
    qtype = qtype.upper()
    if (
        not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}", name)
        or not re.fullmatch("[A-Z]{1,10}", qtype)
        or qtype in ("AXFR", "IXFR")
    ):
        raise ValueError("expected a DNS name and a single record type")
    query = f"{DIG} -q {name} -t {qtype}"
    commands = [RESOLVER, query]
    if server is not None:
        commands.append(f"{query} @{ip_address(server)}")
    config, default, *explicit = observe(run, host, *commands, timeout=15)
    lines = [
        f"{host} {name} {qtype} {_resolver(config)}",
        "default=" + dns_answer(default),
    ]
    if explicit:
        lines.append(f"explicit={server} " + dns_answer(explicit[0]))
    return "\n".join(lines)


SERVICE_NAMES = {
    "dns": ("named", "dnsmasq", "unbound", "pdns_server", "coredns"),
    "frr": ("watchfrr", "zebra", "bgpd", "ospfd", "ospf6d", "isisd", "staticd", "bfdd"),
    "bgp": ("bgpd",),
    "ospf": ("ospfd",),
    "dhcp": ("dhcpd", "dhcrelay", "dhclient", "dnsmasq"),
}


def _processes(result: Observation, names: tuple[str, ...]) -> str:
    if result.error or not result.text:
        return "process=" + (result.error or "unavailable")
    found = {line.strip() for line in result.text.splitlines()}
    return "process=" + ",".join(
        f"{name}:{'seen' if name in found else 'not_seen'}" for name in names
    )


def listeners(
    result: Observation, names: tuple[str, ...], port: int | None, transport: str | None
) -> str:
    if result.error:
        return result.error
    rows = set()
    incomplete = False
    for line in result.text.splitlines():
        fields = line.split()
        if len(fields) < 6 or fields[0] not in ("tcp", "udp"):
            incomplete = True
            continue
        proto, bind = fields[0], fields[4]
        if (transport and proto != transport) or (
            port is not None and bind.rsplit(":", 1)[-1] != str(port)
        ):
            continue
        owners = set(re.findall(r'\("([^"]+)",pid=', line))
        if port is None and not owners.intersection(names):
            incomplete |= not owners
            continue
        rows.add(f"{proto} {bind} owner={','.join(sorted(owners)) or '?'}")
    return (" | ".join(sorted(rows)) or "none_seen") + (
        " (partial visibility)" if incomplete else ""
    )


def service_status(
    run: ExecFn, host: str, service: str, port: int | None, transport: str | None
) -> str:
    service = service.strip().lower()
    if not service or not re.fullmatch(r"[a-z0-9_.-]{1,64}", service):
        raise ValueError("service must be a process/service name")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("port must be between 1 and 65535")
    if transport is not None:
        transport = transport.lower()
        if transport not in {"tcp", "udp"}:
            raise ValueError("transport must be tcp or udp")
    names = SERVICE_NAMES.get(service, (service,))
    processes, sockets = observe(run, host, PROCESSES, LISTENERS)
    return f"{host} {service} {_processes(processes, names)}\nlisteners={listeners(sockets, names, port, transport)}"


def routing_rows(result: Observation, protocol: str, peer: str | None) -> str:
    if result.error:
        return "query=" + result.error
    try:
        data = json.loads(result.text)
    except ValueError:
        return "query=invalid JSON " + result.text[:120]
    if not isinstance(data, dict):
        return "query=unrecognized response"
    if protocol == "bgp":
        groups = {
            af: info["peers"]
            for af, info in data.items()
            if isinstance(info, dict) and "peers" in info
        }
        if "peers" in data:
            groups = {"default": data["peers"]}
    else:
        groups = {"ospf": data.get("neighbors")}
    if not groups or not all(isinstance(table, dict) for table in groups.values()):
        return "query=unrecognized response"
    lines = []
    for af, table in groups.items():
        for key, records in table.items():
            for row in records if isinstance(records, list) else [records]:
                if not isinstance(row, dict):
                    return "query=unrecognized neighbor"
                if (
                    peer is not None
                    and peer != key
                    and not (protocol == "ospf" and peer == row.get("ifaceAddress"))
                ):
                    continue
                if protocol == "bgp":
                    lines.append(
                        f"{af} peer={key} AS={row.get('remoteAs', '?')} state={row.get('state', '?')} rx_prefixes={row.get('pfxRcd', '?')} tx_prefixes={row.get('pfxSnt', '?')}"
                    )
                else:
                    lines.append(
                        f"id={key} address={row.get('ifaceAddress', '?')} interface={row.get('ifaceName', row.get('interfaceName', '?'))} state={row.get('nbrState', '?')} area={row.get('areaId', row.get('area', '?'))}"
                    )
    if not lines:
        return "query=ok " + (
            "no_matching_peer" if any(groups.values()) else "no_neighbors"
        )
    return "query=ok\n" + "\n".join(lines)


def routing_neighbors(run: ExecFn, host: str, protocol: str, peer: str | None) -> str:
    protocol = protocol.lower()
    if protocol not in FRR:
        raise ValueError("protocol must be bgp or ospf")
    processes, result = observe(run, host, PROCESSES, FRR[protocol])
    return f"{host} {protocol} {_processes(processes, (protocol + 'd',))} {routing_rows(result, protocol, peer)}"


def lease_rows(result: Observation, interface: str | None) -> str:
    if result.error:
        return result.error
    latest = {}
    for source in result.text.split("FILE=")[1:]:
        filename, _, text = source.partition("\n")
        for block in re.findall(r"\blease\s*\{([^{}]*)\}", text):
            match = re.search(r'interface\s+"([^"]+)"', block)
            device = match[1] if match else "?"
            if interface is not None and device != interface:
                continue
            fields = re.findall(
                r"(?:^|;)\s*((?:fixed-address|option (?:routers|domain-name-servers|dhcp-server-identifier|dhcp-lease-time)|renew|rebind|expire)\s+[^;]+)",
                block,
            )
            latest[filename, device] = " | ".join(fields) or "no recognized fields"
    return (
        "\n".join(f"{file} {dev} {fields}" for (file, dev), fields in latest.items())
        or "no_matching_record"
    )


def relay_rows(result: Observation, interface: str | None) -> str:
    if result.status == 1 and not result.text:
        return "not_seen"
    if result.status != 0:
        return "unavailable"
    rows = []
    for line in result.text.splitlines():
        devices = re.findall(r"(?:^|\s)-(?:i|id|iu)\s+(\S+)", line)
        if interface and interface not in devices:
            continue
        targets = []
        for token in line.split()[1:]:
            try:
                targets.append(str(ip_address(token)))
            except ValueError:
                continue
        rows.append(
            f"interfaces={','.join(devices) or '?'} targets={','.join(targets) or '?'}"
        )
    return " | ".join(rows) or "no_matching_relay"


def server_rows(
    config: Observation, bindings: Observation, interface: str | None
) -> str:
    match = re.search(r"""(?m)^\s*INTERFACESv4\s*=\s*["']?([^"'\n#]*)""", bindings.text)
    devices = match[1].split() if match else []
    lines = [
        "configured_interfaces=" + (bindings.error or ",".join(devices) or "unknown")
    ]
    if interface and devices and interface not in devices:
        return lines[0] + " no_matching_binding"
    if config.error:
        return lines[0] + " config=" + config.error
    text = re.sub("#[^\n]*", "", config.text)
    blocks = re.findall(r"subnet\s+(\S+)\s+netmask\s+(\S+)\s*\{([^{}]*)\}", text)
    if not blocks:
        return lines[0] + " config=no_supported_subnet_blocks"
    for net, mask, body in blocks:
        try:
            prefix = str(IPv4Network((net, mask), strict=False))
        except ValueError:
            prefix = f"{net} netmask {mask}"
        fields = re.findall(
            r"(?:^|;)\s*((?:range|option (?:routers|domain-name-servers|subnet-mask))\s+[^;]+)",
            body,
        )
        lines.append(f"{prefix} {' | '.join(fields) or 'no range/options seen'}")
    return "\n".join(lines)


def dhcp_status(run: ExecFn, host: str, interface: str | None, role: str) -> str:
    role = role.lower()
    if role not in {"client", "relay", "server"}:
        raise ValueError("role must be client, relay or server")
    dev = _device(interface)
    prefix = f"{host} DHCPv4 {role} {interface or 'all'} "
    if role == "client":
        leases = f'for f in {LEASES}; do [ -e "$f" ] || continue; echo "FILE=$f"; cat "$f"; done'
        processes, addr, route, dns, files = observe(
            run, host, PROCESSES, ADDRESSES + dev, DEFAULT_ROUTE + dev, RESOLVER, leases
        )
        return (
            prefix
            + _processes(processes, ("dhclient",))
            + "\ncurrent: "
            + interfaces(host, addr, False)
            + f"\ndefault={route.error or route.text or 'none'}\n{_resolver(dns)}\nlast lease per file/interface (historical): {lease_rows(files, interface)}"
        )
    if role == "relay":
        processes, relay = observe(run, host, PROCESSES, RELAY)
        return (
            prefix
            + _processes(processes, ("dhcrelay",))
            + " "
            + relay_rows(relay, interface)
        )
    processes, config, bindings = observe(run, host, PROCESSES, DHCP_CONFIG, BINDINGS)
    return (
        prefix
        + _processes(processes, ("dhcpd",))
        + " "
        + server_rows(config, bindings, interface)
    )


def link_counters(result: Observation) -> tuple[dict, dict]:
    records = result.records()
    if result.error or len(records) != 1:
        return {}, {}
    row = records[0]
    stats = row.get("stats64") or row.get("stats") or {}
    counts = {
        f"{side}_{key}": stats.get(side, {}).get(key)
        for side in ("rx", "tx")
        for key in ("bytes", "packets", "errors", "dropped")
    }
    return row, counts


def counter_delta(first: dict, second: dict) -> str:
    fields = []
    for key, old in first.items():
        new = second.get(key)
        change = "?"
        if isinstance(old, int) and isinstance(new, int):
            change = str(new - old) if new >= old else "reset_or_wrap"
        fields.append(f"{key}={change}")
    return " ".join(fields)


def link_stats(run: ExecFn, host: str, interface: str, interval: float | None) -> str:
    _device(interface)
    if interval is not None and not 0 < interval <= 10:
        raise ValueError("interval must be between 0 and 10 seconds")
    command = LINK.format(interface=interface)
    result, speed, queue, classes = observe(
        run,
        host,
        command,
        *(cmd.format(interface=interface) for cmd in (SPEED, QUEUE, CLASSES)),
    )
    start = time.monotonic()
    row, counts = link_counters(result)
    if not row:
        return f"{host} {interface} link={result.error or 'invalid link data'}"
    rate = re.search(r"Speed:\s*([^\n]+)", speed.text)
    lines = [
        f"{host} {interface} carrier={_carrier(row)} speed={speed.error or (rate[1] if rate else 'unknown')}",
        "cumulative "
        + " ".join(
            f"{key}={value if value is not None else '?'}"
            for key, value in counts.items()
        ),
    ]
    for label, data in [("qdisc", queue), ("class", classes)]:
        kept = [
            line.strip()
            for line in data.text.splitlines()
            if line.startswith(("qdisc ", "class ")) or "dropped " in line
        ]
        lines.append(
            label
            + "="
            + (
                data.error
                or " | ".join(kept)
                or ("none" if not data.text else "unrecognized")
            )
        )
    if interval is not None:
        time.sleep(interval)
        (later,) = observe(run, host, command)
        elapsed = time.monotonic() - start
        new_row, new_counts = link_counters(later)
        if not new_row:
            delta = later.error or "invalid link data"
        elif row.get("ifindex") != new_row.get("ifindex"):
            delta = "interface_changed"
        else:
            delta = counter_delta(counts, new_counts)
        lines.append(f"delta elapsed={elapsed:.3f}s {delta}")
    return "\n".join(lines)


class DiagnosticsMixin:
    """Backend-neutral host observations used by the generic diagnosis tools."""

    def show_interfaces(
        self, host_name: str, interface: str | None = None, detail: bool = False
    ) -> str:
        return show_interfaces(self.exec_cmd, host_name, interface, detail)

    def dns_compare(
        self, host_name: str, name: str, server: str | None = None, qtype: str = "A"
    ) -> str:
        return dns_compare(self.exec_cmd, host_name, name, server, qtype)

    def service_status(
        self,
        host_name: str,
        service: str,
        port: int | None = None,
        transport: str | None = None,
    ) -> str:
        return service_status(self.exec_cmd, host_name, service, port, transport)

    def routing_neighbors(
        self, host_name: str, protocol: str, peer: str | None = None
    ) -> str:
        return routing_neighbors(self.exec_cmd, host_name, protocol, peer)

    def dhcp_status(
        self, host_name: str, interface: str | None = None, role: str = "client"
    ) -> str:
        return dhcp_status(self.exec_cmd, host_name, interface, role)

    def link_stats(
        self, host_name: str, interface: str, interval: float | None = None
    ) -> str:
        return link_stats(self.exec_cmd, host_name, interface, interval)
