#!/usr/bin/env python3
"""Refresh Profiles/sources.lock.json and Profiles/packages.lock.json from a green build's reports."""
import argparse
import json
from pathlib import Path
import re

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _require_sha(value, label):
    if not isinstance(value, str) or not HEX40.match(value):
        raise ValueError(f"Invalid 40-char commit SHA for {label}: {value!r}")
    return value


def refresh_openclash_core_lock(current, report):
    updated = json.loads(json.dumps(current))
    changes = []
    if not isinstance(report, dict):
        return updated, changes
    repo = report.get("repository")
    if repo != current.get("repository"):
        raise ValueError(f"OpenClash core repository mismatch: {repo} != {current.get('repository')}")
    sha256 = report.get("archive_sha256") or report.get("sha256")
    if not isinstance(sha256, str) or not HEX64.match(sha256):
        raise ValueError(f"Invalid 64-char SHA-256 for openclash-core: {sha256!r}")
    size = report.get("archive_size") or report.get("size")
    if not isinstance(size, int) or size <= 0:
        raise ValueError(f"Invalid positive size for openclash-core: {size!r}")
    tag = report.get("tag")
    asset = report.get("asset")
    if not isinstance(tag, str) or not tag or not isinstance(asset, str) or not asset:
        raise ValueError("Missing tag or asset in openclash-core report")
    if (updated.get("tag"), updated.get("asset"), updated.get("size"), updated.get("sha256")) != (tag, asset, size, sha256):
        changes.append(f"openclash-core {updated.get('tag', '')} -> {tag}")
        updated["tag"] = tag
        updated["asset"] = asset
        updated["size"] = size
        updated["sha256"] = sha256
    return updated, changes


def refresh_sources_lock(current, report):
    updated = json.loads(json.dumps(current))
    changes = []
    for profile, snap in report.items():
        if profile not in updated:
            continue
        dst = updated[profile]
        if snap.get("url") != dst.get("url"):
            raise ValueError(f"Source URL mismatch for {profile}: {snap.get('url')} != {dst.get('url')}")
        new_commit = _require_sha(snap.get("commit"), f"source.{profile}")
        if dst.get("commit") != new_commit:
            changes.append(f"source:{profile} {dst.get('commit', '')[:8]} -> {new_commit[:8]}")
            dst["commit"] = new_commit
        if "branch" in snap and snap["branch"]:
            dst["branch"] = snap["branch"]
        snap_feeds = snap.get("feeds") or {}
        dst_feeds = dst.get("feeds") or {}
        for feed_name, feed_dst in dst_feeds.items():
            feed_src = snap_feeds.get(feed_name)
            if not isinstance(feed_src, dict):
                continue
            if feed_src.get("url") and feed_src["url"] != feed_dst.get("url"):
                raise ValueError(f"Feed URL mismatch for {profile}.{feed_name}")
            new_feed_sha = _require_sha(feed_src.get("commit"), f"feed.{profile}.{feed_name}")
            if feed_dst.get("commit") != new_feed_sha:
                changes.append(f"feed:{profile}.{feed_name} {feed_dst.get('commit', '')[:8]} -> {new_feed_sha[:8]}")
                feed_dst["commit"] = new_feed_sha
    return updated, changes


def refresh_packages_lock(current, report):
    updated = json.loads(json.dumps(current))
    changes = []
    for key, snap in report.items():
        if key not in updated or not isinstance(snap, dict):
            continue
        dst = updated[key]
        if snap.get("url") and snap["url"] != dst.get("url"):
            raise ValueError(f"Package URL mismatch for {key}: {snap.get('url')} != {dst.get('url')}")
        new_commit = _require_sha(snap.get("commit"), f"package.{key}")
        if dst.get("commit") != new_commit:
            changes.append(f"package:{key} {dst.get('commit', '')[:8]} -> {new_commit[:8]}")
            dst["commit"] = new_commit
    return updated, changes


def refresh(repo, reports):
    all_changes = []
    sources_report = reports / "source-lock.json"
    packages_report = reports / "packages.lock.json"

    if sources_report.is_file():
        sources_path = repo / "Profiles/sources.lock.json"
        current = json.loads(sources_path.read_text(encoding="utf-8"))
        updated, changes = refresh_sources_lock(current, json.loads(sources_report.read_text(encoding="utf-8")))
        if changes:
            sources_path.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8", newline="\n")
            all_changes.extend(changes)

    if packages_report.is_file():
        packages_path = repo / "Profiles/packages.lock.json"
        current = json.loads(packages_path.read_text(encoding="utf-8"))
        updated, changes = refresh_packages_lock(current, json.loads(packages_report.read_text(encoding="utf-8")))
        if changes:
            with packages_path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(updated, indent=2) + "\n")
            all_changes.extend(changes)

    openclash_report = reports / "openclash-core.json"
    openclash_path = repo / "Profiles/openclash-core.lock.json"
    if openclash_report.is_file() and openclash_path.is_file():
        current = json.loads(openclash_path.read_text(encoding="utf-8"))
        updated, changes = refresh_openclash_core_lock(current, json.loads(openclash_report.read_text(encoding="utf-8")))
        if changes:
            with openclash_path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps(updated, indent=2) + "\n")
            all_changes.extend(changes)

    return all_changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--reports", type=Path, required=True)
    args = parser.parse_args()
    changes = refresh(args.repo, args.reports)
    if changes:
        print("Updated lock entries:")
        for line in changes:
            print("  - " + line)
    else:
        print("Lock files already match the green build reports.")


if __name__ == "__main__":
    main()
