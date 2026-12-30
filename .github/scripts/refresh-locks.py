#!/usr/bin/env python3
"""Refresh Profiles/*.lock.json from any verified green ZWRT device build's evidence."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from actions_evidence import (
    DEVICE_WORKFLOWS,
    artifact_for_run,
    device_run,
    download_zip,
    require,
    require_steps,
    unzip_firmware,
)
import profile_registry

HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


class SourceMismatchError(ValueError):
    """Raised when a build run used an alternate upstream repository or branch."""


def _excluded_feeds():
    spec = importlib.util.spec_from_file_location("device_sources", Path(__file__).with_name("device-sources.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return set(mod.EXCLUDED)


def _require_sha(value, label):
    if not isinstance(value, str) or not HEX40.match(value):
        raise ValueError(f"Invalid 40-char commit SHA for {label}: {value!r}")
    return value


def _write_json(path, payload):
    with Path(path).open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(payload, indent=2) + "\n")


def refresh_openclash_core_lock(current, report):
    updated = json.loads(json.dumps(current))
    changes = []
    if not isinstance(report, dict):
        return updated, changes
    repo = report.get("repository")
    if repo != current.get("repository"):
        raise ValueError(f"OpenClash core repository mismatch: {repo} != {current.get('repository')}")
    sha256 = report.get("sha256")
    if not isinstance(sha256, str) or not HEX64.match(sha256):
        raise ValueError(f"Invalid 64-char SHA-256 for openclash-core: {sha256!r}")
    size = report.get("size")
    if type(size) is not int or size <= 0:
        raise ValueError(f"Invalid positive size for openclash-core: {size!r}")
    tag = report.get("tag")
    asset = report.get("asset")
    if not isinstance(tag, str) or not tag or not isinstance(asset, str) or not asset:
        raise ValueError("Missing tag or asset in openclash-core report")

    if isinstance(updated.get("arches"), dict):
        arch = report.get("arch")
        if not arch:
            for candidate, prefix in (("arm64", "mihomo-linux-arm64-"),
                                      ("amd64", "mihomo-linux-amd64-"),
                                      ("armv7", "mihomo-linux-armv7-")):
                if asset.startswith(prefix):
                    arch = candidate
                    break
        arch = arch or "arm64"
        dst = updated["arches"].setdefault(arch, {})
        if (dst.get("tag"), dst.get("asset"), dst.get("size"), dst.get("sha256")) != (tag, asset, size, sha256):
            changes.append(f"openclash-core:{arch} {dst.get('tag', '')} -> {tag}")
            dst["tag"] = tag
            dst["asset"] = asset
            dst["size"] = size
            dst["sha256"] = sha256
        return updated, changes

    if (updated.get("tag"), updated.get("asset"), updated.get("size"), updated.get("sha256")) != (tag, asset, size, sha256):
        changes.append(f"openclash-core {updated.get('tag', '')} -> {tag}")
        updated["tag"] = tag
        updated["asset"] = asset
        updated["size"] = size
        updated["sha256"] = sha256
    return updated, changes


def refresh_sources_lock(current, report, excluded_feeds=None, channel_map=None):
    updated = json.loads(json.dumps(current))
    changes = []
    excluded = _excluded_feeds() if excluded_feeds is None else set(excluded_feeds)
    for profile, snap in report.items():
        lock_key = profile if profile in updated else (channel_map or {}).get(profile)
        if not lock_key or lock_key not in updated:
            continue
        dst = updated[lock_key]
        if snap.get("url") != dst.get("url"):
            raise SourceMismatchError(f"Source URL mismatch for {lock_key}: {snap.get('url')} != {dst.get('url')}")
        if snap.get("branch") and dst.get("branch") and snap["branch"] != dst["branch"]:
            raise SourceMismatchError(f"Source branch mismatch for {lock_key}: {snap.get('branch')} != {dst.get('branch')}")
        new_commit = _require_sha(snap.get("commit"), f"source.{lock_key}")
        if dst.get("commit") != new_commit:
            changes.append(f"source:{lock_key} {dst.get('commit', '')[:8]} -> {new_commit[:8]}")
            dst["commit"] = new_commit

        snap_feeds = snap.get("feeds")
        if not isinstance(snap_feeds, dict) or not snap_feeds:
            continue
        dst_feeds = dst.setdefault("feeds", {})
        effective_snap = {name: item for name, item in snap_feeds.items() if name not in excluded}
        for feed_name in list(dst_feeds):
            if feed_name not in effective_snap:
                del dst_feeds[feed_name]
                changes.append(f"feed:{lock_key}.{feed_name} removed")
        for feed_name, feed_src in sorted(effective_snap.items()):
            if not isinstance(feed_src, dict):
                raise ValueError(f"Invalid feed entry for {lock_key}.{feed_name}")
            new_feed_sha = _require_sha(feed_src.get("commit"), f"feed.{lock_key}.{feed_name}")
            feed_url = feed_src.get("url")
            if feed_name not in dst_feeds:
                if not isinstance(feed_url, str) or not feed_url:
                    raise ValueError(f"Missing feed URL for new feed {lock_key}.{feed_name}")
                dst_feeds[feed_name] = {"url": feed_url, "commit": new_feed_sha}
                changes.append(f"feed:{lock_key}.{feed_name} added @ {new_feed_sha[:8]}")
                continue
            feed_dst = dst_feeds[feed_name]
            if feed_url and feed_url.removesuffix(".git") != (feed_dst.get("url") or "").removesuffix(".git"):
                raise ValueError(f"Feed URL mismatch for {lock_key}.{feed_name}")
            if feed_dst.get("commit") != new_feed_sha:
                changes.append(f"feed:{lock_key}.{feed_name} {feed_dst.get('commit', '')[:8]} -> {new_feed_sha[:8]}")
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


def download_verified_run_reports(github_repo, run_id, dest_dir, *, branch="main", workflows=None):
    """Fetch source-lock/packages.lock/openclash-core from the winning attempt's verified firmware artifact."""
    allowed = workflows if workflows is not None else DEVICE_WORKFLOWS
    run = device_run(github_repo, run_id, branch)
    profile = next((name for name, wf in allowed.items() if wf == (run.get("path") or "").split("@", 1)[0]), None)
    require(profile is not None, f"RUN_ID must belong to a declared device workflow ({', '.join(sorted(allowed.values()))})")
    require(run.get("conclusion") == "success", f"Run {run_id} did not succeed ({run.get('conclusion')})")
    attempt = int(run["run_attempt"])
    artifact, selected = artifact_for_run(github_repo, run, profile, "firmware", only_attempt=attempt)
    require(selected == attempt, "Selected firmware artifact does not match the winning attempt")
    require_steps(
        github_repo,
        run_id,
        attempt,
        {"Compile Firmware", "Verify and Package Device Firmware", "Upload Validated Firmware"},
    )
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    archive = dest_dir / "firmware.zip"
    download_zip(github_repo, artifact, archive)
    extracted = dest_dir / "extracted"
    unzip_firmware(archive, extracted)
    reports_dir = extracted / "wrt/upload"
    require(
        (reports_dir / "source-lock.json").is_file() or (reports_dir / "packages.lock.json").is_file(),
        f"Lock provenance missing in run {run_id} attempt {attempt}",
    )
    return reports_dir, attempt


def refresh(repo, reports):
    all_changes = []
    sources_report = reports / "source-lock.json"
    packages_report = reports / "packages.lock.json"
    channel_map = {
        name: profile_registry.source_lock_key(name, data)
        for name, data in profile_registry.discover_profiles(repo).items()
    }

    if sources_report.is_file():
        sources_path = repo / "Profiles/sources.lock.json"
        current = json.loads(sources_path.read_text(encoding="utf-8"))
        updated, changes = refresh_sources_lock(
            current,
            json.loads(sources_report.read_text(encoding="utf-8")),
            channel_map=channel_map,
        )
        if changes:
            _write_json(sources_path, updated)
            all_changes.extend(changes)

    if packages_report.is_file():
        packages_path = repo / "Profiles/packages.lock.json"
        current = json.loads(packages_path.read_text(encoding="utf-8"))
        updated, changes = refresh_packages_lock(current, json.loads(packages_report.read_text(encoding="utf-8")))
        if changes:
            _write_json(packages_path, updated)
            all_changes.extend(changes)

    openclash_report = reports / "openclash-core.json"
    openclash_path = repo / "Profiles/openclash-core.lock.json"
    if openclash_report.is_file() and openclash_path.is_file():
        current = json.loads(openclash_path.read_text(encoding="utf-8"))
        updated, changes = refresh_openclash_core_lock(current, json.loads(openclash_report.read_text(encoding="utf-8")))
        if changes:
            _write_json(openclash_path, updated)
            all_changes.extend(changes)

    return all_changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--reports", type=Path)
    group.add_argument("--from-run", dest="from_run")
    parser.add_argument("--github-repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--branch", default="main")
    parser.add_argument(
        "--skip-mismatched-source",
        action="store_true",
        help="Exit 0 with a notice if source URL/branch differs from Profiles/sources.lock.json (for automatic workflow_run triggers)",
    )
    args = parser.parse_args()

    try:
        if args.from_run:
            with tempfile.TemporaryDirectory(prefix="refresh-locks-") as tmp:
                reports_dir, attempt = download_verified_run_reports(
                    args.github_repo,
                    args.from_run,
                    Path(tmp),
                    branch=args.branch,
                    workflows=profile_registry.device_workflows(args.repo),
                )
                print(f"Verified device run {args.from_run} attempt {attempt} on {args.branch}.")
                changes = refresh(args.repo, reports_dir)
        else:
            changes = refresh(args.repo, args.reports)
    except SourceMismatchError as exc:
        if args.skip_mismatched_source:
            print(f"::notice::Skipping automatic lock refresh for alternate upstream build: {exc}")
            return
        raise

    if changes:
        print("Updated lock entries:")
        for line in changes:
            print("  - " + line)
    else:
        print("Lock files already match the green build reports.")


if __name__ == "__main__":
    main()
