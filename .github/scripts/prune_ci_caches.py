#!/usr/bin/env python3
"""Prune stale auxiliary CI caches (ci-test-cache-v1-*, ci-integration-cargo-*, ci-ucode-*, ci-rustup-*)."""
import argparse
import json
import os
import re
import subprocess
import sys

SIMPLE_PREFIXES = (
    "ci-test-cache-v1-",
    "ci-integration-cargo-",
    "ci-ucode-",
)
RUSTUP_GROUP_RE = re.compile(r"^(ci-rustup-.+)-\d+\.\d+\.\d+(?:[-+].+)?$")


def _group_key(cache_key: str) -> str | None:
    for prefix in SIMPLE_PREFIXES:
        if cache_key.startswith(prefix):
            return prefix
    match = RUSTUP_GROUP_RE.match(cache_key)
    if match:
        return match.group(1) + "-"
    return None


def select_deletions(entries: list[dict], *, keep: int = 1) -> list[dict]:
    """Keep the newest `keep` entries per auxiliary CI cache group; never touch wrt-* caches."""
    groups: dict[str, list[dict]] = {}
    for entry in entries:
        key = entry.get("key") or ""
        group = _group_key(key)
        if group is None:
            continue
        groups.setdefault(group, []).append(entry)

    victims: list[dict] = []
    for group in sorted(groups):
        ordered = sorted(groups[group], key=lambda item: item.get("createdAt") or "", reverse=True)
        victims.extend(ordered[keep:])
    return victims


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--ref", default="")
    parser.add_argument("--keep", type=int, default=1)
    parser.add_argument("--apply", action="store_true", help="Delete stale caches (default is dry-run preview)")
    args = parser.parse_args(argv)
    if not args.repo:
        raise ValueError("Missing --repo or GITHUB_REPOSITORY")

    cmd = ["gh", "cache", "list", "--repo", args.repo, "--limit", "100", "--json", "id,key,createdAt,sizeInBytes"]
    if args.ref:
        cmd.extend(["--ref", args.ref])
    entries = json.loads(subprocess.check_output(cmd, text=True))
    victims = select_deletions(entries, keep=max(1, args.keep))
    if not victims:
        print("No stale auxiliary CI caches to prune.")
        return 0

    mode = "Pruning" if args.apply else "Dry-run would prune"
    print(f"{mode} {len(victims)} stale auxiliary CI cache(s):")
    for entry in victims:
        print(f"  - id={entry['id']} key={entry['key']}")
        if not args.apply:
            continue
        result = subprocess.run(
            ["gh", "cache", "delete", str(entry["id"]), "--repo", args.repo],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if result.returncode and "404" not in (result.stderr or ""):
            raise RuntimeError(result.stderr or f"gh cache delete failed for {entry['id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
