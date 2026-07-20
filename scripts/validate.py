#!/usr/bin/env python3
"""Validate the manifest, rule sources, generated output and Phase 1 contract."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from generate import render_ai
from rulelib import DESKTOP_TYPES, Rule, parse_rule_file, validate_ordered_rules


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_CONTRACTS = {
    "anthropicRuleProvider": "kanlac-anthropic",
    "openaiRuleProvider": "kanlac-openai",
    "spotifyRuleProvider": "kanlac-spotify",
    "anthropicPolicyGroup": "🤖 ANTHROPIC",
    "openaiPolicyGroup": "🤖 OPENAI",
    "proxyProviders": ["yfho", "legal"],
    "nodePrefixes": {"yfho": "YFHO-", "legal": "LEGAL-"},
    "failClosedProxy": "REJECT-DROP",
}
REQUIRED_AI_RULES = {
    "DOMAIN-SUFFIX,anthropic.com",
    "DOMAIN-SUFFIX,claude.ai",
    "DOMAIN-SUFFIX,openai.com",
    "DOMAIN-SUFFIX,chatgpt.com",
    "DOMAIN-KEYWORD,codex",
    "DOMAIN-SUFFIX,auth0.com",
    "DOMAIN-SUFFIX,workos.com",
    "DOMAIN-SUFFIX,workoscdn.com",
    "DOMAIN-SUFFIX,livekit.cloud",
    "DOMAIN-SUFFIX,arkoselabs.com",
    "DOMAIN-SUFFIX,challenges.cloudflare.com",
}


def fail(message: str) -> None:
    raise ValueError(message)


def safe_file(relative_path: str) -> Path:
    path = (ROOT / relative_path).resolve()
    if ROOT not in path.parents or not path.is_file():
        fail(f"manifest.json: invalid repository file {relative_path!r}")
    return path


def validate_manifest() -> tuple[dict[str, str], int, int]:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schemaVersion") != 1:
        fail("manifest.json: unsupported schemaVersion")
    if manifest.get("namespace") != "kanlac":
        fail("manifest.json: namespace must remain 'kanlac'")
    if manifest.get("contracts") != REQUIRED_CONTRACTS:
        fail("manifest.json: Phase 1 routing contracts changed")
    if manifest["rulesets"]["anthropic"].get("providerName") != REQUIRED_CONTRACTS["anthropicRuleProvider"]:
        fail("manifest.json: Anthropic ruleset does not use the fixed provider name")
    if manifest["rulesets"]["openai"].get("providerName") != REQUIRED_CONTRACTS["openaiRuleProvider"]:
        fail("manifest.json: OpenAI ruleset does not use the fixed provider name")
    if manifest["rulesets"]["spotify"].get("providerName") != REQUIRED_CONTRACTS["spotifyRuleProvider"]:
        fail("manifest.json: Spotify ruleset does not use the fixed provider name")

    capabilities = manifest.get("capabilities", {})
    provider_names: set[str] = set()
    provider_urls: dict[str, str] = {}
    hashes: dict[str, str] = {}
    parsed_by_name: dict[str, list[Rule]] = {}

    for name, spec in manifest.get("rulesets", {}).items():
        provider_name = spec.get("providerName")
        if provider_name:
            if not provider_name.startswith(f"{manifest['namespace']}-"):
                fail(f"manifest.json: {name} providerName must use the repository namespace")
            if provider_name in provider_names:
                fail(f"manifest.json: duplicate providerName {provider_name!r}")
            provider_names.add(provider_name)

        url = spec.get("url")
        if url:
            if url in provider_urls and provider_urls[url] != provider_name:
                fail(
                    f"manifest.json: providers {provider_urls[url]!r} and {provider_name!r} "
                    "use the same source URL"
                )
            provider_urls[url] = provider_name

        kind = spec.get("kind")
        if kind in {"local", "generated"}:
            capability_name = spec.get("capability")
            capability = capabilities.get(capability_name, {})
            allowed_types = set(capability.get("ruleTypes", []))
            if not allowed_types:
                fail(f"manifest.json: {name} has unknown or empty capability {capability_name!r}")

            source_paths = spec.get("sources", []) if kind == "generated" else [spec["path"]]
            rules = []
            for relative_path in source_paths:
                path = safe_file(relative_path)
                rules.extend(parse_rule_file(path, allowed_types))
                hashes[relative_path] = hashlib.sha256(path.read_bytes()).hexdigest()
            validate_ordered_rules(rules)
            parsed_by_name[name] = rules
        elif kind == "upstream":
            parsed = urlparse(url or "")
            if parsed.scheme != "https" or not parsed.netloc:
                fail(f"manifest.json: {name} upstream URL must use HTTPS")
        else:
            fail(f"manifest.json: invalid kind for {name}")

    ai_rules = parsed_by_name["ai"]
    desktop_rules = parsed_by_name["ai-desktop-process"]
    missing = REQUIRED_AI_RULES.difference(rule.text for rule in ai_rules)
    if missing:
        fail(f"AI rules are missing core/authentication dependencies: {sorted(missing)}")
    if any(rule.rule_type.startswith("PROCESS-") for rule in ai_rules):
        fail("cross-client AI sources contain desktop-only PROCESS rules")
    if any(rule.rule_type not in DESKTOP_TYPES for rule in desktop_rules):
        fail("desktop AI source contains a non-process rule")

    migration = manifest.get("migration", {})
    expected = (migration.get("crossClientRuleCount"), migration.get("desktopRuleCount"))
    actual = (len(ai_rules), len(desktop_rules))
    if actual != expected or sum(actual) != migration.get("legacyRuleCount"):
        fail(f"migration rule counts changed: expected={expected}, actual={actual}")
    migrated_set = "\n".join(sorted(rule.text for rule in ai_rules + desktop_rules)) + "\n"
    migrated_digest = hashlib.sha256(migrated_set.encode("utf-8")).hexdigest()
    if migrated_digest != migration.get("legacySetSha256"):
        fail(
            "migrated AI rule set differs from the 84-rule legacy baseline: "
            f"expected={migration.get('legacySetSha256')}, actual={migrated_digest}"
        )

    output_path, rendered, rendered_count = render_ai()
    if output_path.read_text(encoding="utf-8") != rendered:
        fail(f"{output_path.relative_to(ROOT)} is stale; run python3 scripts/generate.py")
    if rendered_count != len(ai_rules):
        fail("generated AI rule count does not match its sources")
    hashes[output_path.relative_to(ROOT).as_posix()] = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return hashes, len(ai_rules), len(desktop_rules)


def main() -> int:
    try:
        hashes, ai_count, desktop_count = validate_manifest()
    except (KeyError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"validation failed: {error}", file=sys.stderr)
        return 1

    print(
        f"ok migration legacy={ai_count + desktop_count} "
        f"cross-client={ai_count} desktop={desktop_count} missing=0 added=0"
    )
    for path, digest in sorted(hashes.items()):
        print(f"ok {path} sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
