#!/usr/bin/env python3
"""Apply ordered non-upstream target patches from Devices/<DEVICE>/target-patches/*.patch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import device_assets
import profile_registry


def discover_patches(repo, profile_name):
    """Return sorted *.patch paths configured for the device profile."""
    profile = profile_registry.load_profile(repo, profile_name)
    patch_dir = profile_registry.target_patches_dir(repo, profile_name, profile)
    if not patch_dir.is_dir():
        return []
    return sorted(p for p in patch_dir.iterdir() if p.is_file() and p.suffix == ".patch")


def _git_apply(tree, patch_path, *extra_args):
    return subprocess.run(
        ["git", "apply", "--whitespace=nowarn", *extra_args, str(patch_path)],
        cwd=tree,
        capture_output=True,
        text=True,
    )


def apply_patches(repo, tree, profile_name, *, check_only=False, report_path=None):
    """Verify and apply ordered *.patch files for a non-upstream device."""
    repo = Path(repo).resolve()
    tree = Path(tree).resolve()
    patches = discover_patches(repo, profile_name)
    records = []
    applied_count = 0

    for patch_path in patches:
        rel = patch_path.relative_to(repo).as_posix()
        digest = hashlib.sha256(patch_path.read_bytes()).hexdigest()

        # Detect idempotent re-runs cleanly before attempting forward apply.
        rev = _git_apply(tree, patch_path, "--reverse", "--check")
        if rev.returncode == 0:
            records.append({"patch": rel, "sha256": digest, "status": "already_applied"})
            continue

        fwd_check = _git_apply(tree, patch_path, "--check")
        if fwd_check.returncode != 0:
            detail = (fwd_check.stderr or fwd_check.stdout).strip()
            raise ValueError(f"Target patch failed check ({rel}): {detail}")

        if check_only:
            records.append({"patch": rel, "sha256": digest, "status": "check_ok"})
            continue

        fwd = _git_apply(tree, patch_path)
        if fwd.returncode != 0:
            detail = (fwd.stderr or fwd.stdout).strip()
            raise ValueError(f"Target patch failed to apply ({rel}): {detail}")
        applied_count += 1
        records.append({"patch": rel, "sha256": digest, "status": "applied"})

    report = {
        "schema": 1,
        "profile": profile_name,
        "check_only": check_only,
        "total": len(patches),
        "applied": applied_count,
        "patches": records,
    }
    if report_path is not None:
        device_assets.write_text(report_path, json.dumps(report, indent=2) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    parser.add_argument("--tree", type=Path, default=Path.cwd())
    parser.add_argument("--check", action="store_true", help="Dry-run check without modifying tree")
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()

    report_path = args.report
    if report_path is None and not args.check:
        reports_dir = Path(os.environ.get("WRT_BUILD_REPORTS") or (args.repo.resolve() / "build-reports"))
        reports_dir.mkdir(parents=True, exist_ok=True)
        report_path = reports_dir / "target-patches.json"

    report = apply_patches(
        args.repo,
        args.tree,
        args.profile,
        check_only=args.check,
        report_path=report_path,
    )
    if report["total"] == 0:
        print(f"==> [{args.profile}] 无非上游 target-patches 补丁，跳过。")
    elif args.check:
        print(f"==> [{args.profile}] target-patches 预检通过（共 {report['total']} 个补丁）。")
    else:
        print(f"==> [{args.profile}] target-patches 处理完成（新应用 {report['applied']}/{report['total']} 个补丁）。")


if __name__ == "__main__":
    main()
