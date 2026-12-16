"""Pure parser and contract checks for shared host diagnostics."""

from __future__ import annotations

import pytest

from nika.service.lab.diagnostics import CLASSES, Observation, dns_answer, service_status

pytestmark = pytest.mark.unit


def test_dns_answer_only_returns_answer_section_records() -> None:
    result = Observation(
        """;; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1
;; QUESTION SECTION:
;example.test. IN A

;; ANSWER SECTION:
example.test. 60 IN A 192.0.2.10

;; SERVER: 192.0.2.53#53(192.0.2.53) (UDP)
;; Query time: 3 msec
""",
        0,
    )

    output = dns_answer(result)

    assert output.startswith("NOERROR answer=example.test. 60 IN A 192.0.2.10")
    assert "QUESTION SECTION" not in output
    assert "Query time: 3 msec" in output


def test_link_class_observation_includes_statistics() -> None:
    assert CLASSES == "tc -s class show dev {interface}"


def test_service_status_rejects_shell_like_filters() -> None:
    def never_run(*args: object, **kwargs: object) -> str:
        raise AssertionError("command should not be executed")

    with pytest.raises(ValueError, match="service"):
        service_status(never_run, "pc1", "dns;cat /etc/passwd", None, None)

    with pytest.raises(ValueError, match="transport"):
        service_status(never_run, "pc1", "dns", None, "sctp")
