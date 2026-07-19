#!/usr/bin/env python3
"""Validate public, policy-free proxy rules without third-party dependencies."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
ALLOWED_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "IP-CIDR", "IP-CIDR6"}
IP_TYPES = {"IP-CIDR", "IP-CIDR6"}
REQUIRED_AI_RULES = {
    "DOMAIN-SUFFIX,anthropic.com",
    "DOMAIN-SUFFIX,claude.ai",
    "DOMAIN-SUFFIX,openai.com",
    "DOMAIN-SUFFIX,chatgpt.com",
}
DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")


def fail(message: str) -> None:
    raise ValueError(message)


def validate_rule_file(path: Path) -> tuple[list[str], str]:
    rules: list[str] = []
    seen: set[str] = set()

    for line_number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        rule = raw.strip()
        if not rule or rule.startswith("#"):
            continue

        parts = [part.strip() for part in rule.split(",")]
        rule_type = parts[0]
        if rule_type not in ALLOWED_TYPES:
            fail(f"{path}:{line_number}: unsupported rule type {rule_type!r}")

        expected_fields = 3 if rule_type in IP_TYPES else 2
        if len(parts) != expected_fields:
            fail(f"{path}:{line_number}: expected {expected_fields} fields; policies are not allowed")
        if rule_type in IP_TYPES and parts[2] != "no-resolve":
            fail(f"{path}:{line_number}: IP rules must end with no-resolve")

        if rule_type in IP_TYPES:
            network = ipaddress.ip_network(parts[1], strict=False)
            if rule_type == "IP-CIDR" and network.version != 4:
                fail(f"{path}:{line_number}: IP-CIDR requires IPv4")
            if rule_type == "IP-CIDR6" and network.version != 6:
                fail(f"{path}:{line_number}: IP-CIDR6 requires IPv6")
        elif rule_type != "DOMAIN-KEYWORD" and not DOMAIN_RE.fullmatch(parts[1]):
            fail(f"{path}:{line_number}: invalid domain {parts[1]!r}")

        normalized = ",".join(parts)
        if normalized in seen:
            fail(f"{path}:{line_number}: duplicate rule {normalized!r}")
        seen.add(normalized)
        rules.append(normalized)

    if not rules:
        fail(f"{path}: rule file is empty")

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return rules, digest


def validate_manifest() -> dict[str, str]:
    manifest_path = ROOT / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schemaVersion") != 1:
        fail("manifest.json: unsupported schemaVersion")

    provider_names: set[str] = set()
    hashes: dict[str, str] = {}
    for name, spec in manifest.get("rulesets", {}).items():
        provider_name = spec.get("providerName", "")
        if not provider_name.startswith(f"{manifest['namespace']}-"):
            fail(f"manifest.json: {name} providerName must use the repository namespace")
        if provider_name in provider_names:
            fail(f"manifest.json: duplicate providerName {provider_name!r}")
        provider_names.add(provider_name)

        if spec.get("kind") == "local":
            path = (ROOT / spec["path"]).resolve()
            if ROOT not in path.parents or not path.is_file():
                fail(f"manifest.json: invalid local path for {name}")
            rules, digest = validate_rule_file(path)
            hashes[spec["path"]] = digest
            if name == "ai" and not REQUIRED_AI_RULES.issubset(rules):
                missing = sorted(REQUIRED_AI_RULES.difference(rules))
                fail(f"{spec['path']}: missing required AI rules: {missing}")
        elif spec.get("kind") == "upstream":
            parsed = urlparse(spec.get("url", ""))
            if parsed.scheme != "https" or not parsed.netloc:
                fail(f"manifest.json: {name} upstream URL must use HTTPS")
        else:
            fail(f"manifest.json: invalid kind for {name}")

    return hashes


def main() -> int:
    try:
        hashes = validate_manifest()
    except (KeyError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"validation failed: {error}", file=sys.stderr)
        return 1

    for path, digest in sorted(hashes.items()):
        print(f"ok {path} sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
