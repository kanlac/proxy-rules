"""Shared parsing and validation helpers for policy-free rule sources."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path


CROSS_CLIENT_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6"}
DESKTOP_TYPES = {"PROCESS-NAME", "PROCESS-PATH-REGEX"}
IP_TYPES = {"IP-CIDR", "IP-CIDR6"}
DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX"}
DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$"
)


@dataclass(frozen=True)
class Rule:
    text: str
    rule_type: str
    value: str
    path: Path
    line_number: int

    @property
    def location(self) -> str:
        return f"{self.path}:{self.line_number}"


def fail(message: str) -> None:
    raise ValueError(message)


def parse_rule_file(path: Path, allowed_types: set[str]) -> list[Rule]:
    rules: list[Rule] = []

    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue

        parts = [part.strip() for part in text.split(",")]
        rule_type = parts[0]
        if rule_type not in allowed_types:
            fail(f"{path}:{line_number}: unsupported rule type {rule_type!r}")

        expected_fields = 3 if rule_type in IP_TYPES else 2
        if len(parts) != expected_fields:
            fail(
                f"{path}:{line_number}: expected {expected_fields} fields; "
                "client policy suffixes are not allowed"
            )
        if not parts[1]:
            fail(f"{path}:{line_number}: empty rule value")

        if rule_type in IP_TYPES:
            if parts[2] != "no-resolve":
                fail(f"{path}:{line_number}: IP rules must end with no-resolve")
            network = ipaddress.ip_network(parts[1], strict=False)
            if str(network) != parts[1]:
                fail(f"{path}:{line_number}: CIDR must use its canonical network address")
            if rule_type == "IP-CIDR" and network.version != 4:
                fail(f"{path}:{line_number}: IP-CIDR requires IPv4")
            if rule_type == "IP-CIDR6" and network.version != 6:
                fail(f"{path}:{line_number}: IP-CIDR6 requires IPv6")
        elif rule_type in DOMAIN_TYPES and not DOMAIN_RE.fullmatch(parts[1]):
            fail(f"{path}:{line_number}: invalid domain {parts[1]!r}")

        rules.append(Rule(",".join(parts), rule_type, parts[1], path, line_number))

    if not rules:
        fail(f"{path}: rule file is empty")
    return rules


def validate_ordered_rules(rules: list[Rule]) -> None:
    seen: dict[str, Rule] = {}
    for index, rule in enumerate(rules):
        if rule.text in seen:
            fail(f"{rule.location}: duplicate rule; first declared at {seen[rule.text].location}")
        seen[rule.text] = rule

        for earlier in rules[:index]:
            if _shadows(earlier, rule):
                fail(
                    f"{rule.location}: rule is shadowed by earlier broader rule "
                    f"{earlier.text!r} at {earlier.location}"
                )


def _shadows(earlier: Rule, later: Rule) -> bool:
    if earlier.rule_type == "DOMAIN-SUFFIX" and later.rule_type in DOMAIN_TYPES:
        return later.value == earlier.value or later.value.endswith(f".{earlier.value}")
    if earlier.rule_type == "DOMAIN-KEYWORD" and later.rule_type in DOMAIN_TYPES | {"DOMAIN-KEYWORD"}:
        return earlier.value.lower() in later.value.lower()
    if earlier.rule_type in IP_TYPES and later.rule_type == earlier.rule_type:
        return ipaddress.ip_network(later.value).subnet_of(ipaddress.ip_network(earlier.value))
    return False
