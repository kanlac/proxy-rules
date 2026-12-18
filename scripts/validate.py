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
    "googleRuleProvider": "kanlac-google",
    "spotifyRuleProvider": "kanlac-spotify",
    "anthropicPolicyGroup": "ANTHROPIC",
    "openaiPolicyGroup": "OPENAI",
    "googlePolicyGroup": "GOOGLE",
    "googleClientGeosite": "google",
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
# Google coverage that keyword fallbacks cannot provide (brand TLDs, short
# links, static/CDN hosts) plus the keywords themselves and the Antigravity
# backend. Removing any of these silently leaks Google traffic.
REQUIRED_GOOGLE_RULES = {
    "DOMAIN-KEYWORD,google",
    "DOMAIN-KEYWORD,youtube",
    "DOMAIN-KEYWORD,gemini",
    "DOMAIN-SUFFIX,google",
    "DOMAIN-SUFFIX,goog",
    "DOMAIN-SUFFIX,gstatic.com",
    "DOMAIN-SUFFIX,ggpht.com",
    "DOMAIN-SUFFIX,gvt1.com",
    "DOMAIN-SUFFIX,ytimg.com",
    "DOMAIN-SUFFIX,youtu.be",
    "DOMAIN-SUFFIX,g.co",
    "DOMAIN-SUFFIX,goo.gl",
    "DOMAIN-SUFFIX,gmail.com",
    "DOMAIN-SUFFIX,1e100.net",
    "DOMAIN-SUFFIX,doubleclick.net",
    "DOMAIN-SUFFIX,recaptcha.net",
    "DOMAIN-SUFFIX,cloudcode-pa.googleapis.com",
    "DOMAIN-SUFFIX,daily-cloudcode-pa.googleapis.com",
    "DOMAIN-SUFFIX,antigravity.google",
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
    if manifest["rulesets"]["google"].get("providerName") != REQUIRED_CONTRACTS["googleRuleProvider"]:
        fail("manifest.json: Google ruleset does not use the fixed provider name")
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
    missing_google = REQUIRED_GOOGLE_RULES.difference(rule.text for rule in parsed_by_name["google"])
    if missing_google:
        fail(f"Google rules are missing required coverage: {sorted(missing_google)}")
    if any(rule.rule_type.startswith("PROCESS-") for rule in ai_rules):
        fail("cross-client AI sources contain desktop-only PROCESS rules")
    if any(rule.rule_type not in DESKTOP_TYPES for rule in desktop_rules):
        fail("desktop AI source contains a non-process rule")

    # The frozen 84-rule baseline must stay byte-identical to its recorded
    # digest, and every baseline rule must survive in the same capability
    # class. New rules may be added freely; dropping a legacy rule requires an
    # explicit, reviewed baseline change.
    migration = manifest.get("migration", {})
    baseline_path = safe_file(migration.get("legacyRulesPath", ""))
    baseline_bytes = baseline_path.read_bytes()
    baseline_digest = hashlib.sha256(baseline_bytes).hexdigest()
    if baseline_digest != migration.get("legacySetSha256"):
        fail(
            f"{baseline_path.relative_to(ROOT)} differs from the recorded legacy digest: "
            f"expected={migration.get('legacySetSha256')}, actual={baseline_digest}"
        )
    baseline = baseline_bytes.decode("utf-8").splitlines()
    if len(baseline) != migration.get("legacyRuleCount") or len(set(baseline)) != len(baseline):
        fail("legacy baseline count changed or contains duplicates")
    legacy_desktop = {rule for rule in baseline if rule.split(",", 1)[0] in DESKTOP_TYPES}
    legacy_cross = set(baseline) - legacy_desktop
    expected = (migration.get("crossClientRuleCount"), migration.get("desktopRuleCount"))
    if (len(legacy_cross), len(legacy_desktop)) != expected:
        fail(f"legacy baseline partition changed: expected={expected}")
    lost = sorted(
        (legacy_cross - {rule.text for rule in ai_rules})
        | (legacy_desktop - {rule.text for rule in desktop_rules})
    )
    if lost:
        fail(f"legacy rules were dropped or moved across capability classes: {lost}")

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
        f"ok legacy baseline preserved; current={ai_count + desktop_count} "
        f"cross-client={ai_count} desktop={desktop_count}"
    )
    for path, digest in sorted(hashes.items()):
        print(f"ok {path} sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
