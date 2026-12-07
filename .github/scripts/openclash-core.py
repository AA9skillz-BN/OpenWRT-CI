#!/usr/bin/env python3
"""Install a verified official static Mihomo core into the OpenClash package for any supported ZWRT architecture."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import urllib.request

from build_snapshot import replay
import device_assets
import profile_registry

REPOSITORY = "MetaCubeX/mihomo"
MAX_ARCHIVE = 40 * 1024 * 1024
MAX_BINARY = 100 * 1024 * 1024
PRESERVE_CORE = device_assets.OPENCLASH_PRESERVE_CORE

ARCH_SPECS = {
    "arm64": {
        "asset_prefix": "mihomo-linux-arm64-",
        "elf_class": 2,
        "elf_machine": 183,
        "label": "ARM64",
    },
    "amd64": {
        "asset_prefix": "mihomo-linux-amd64-compatible-",
        "elf_class": 2,
        "elf_machine": 62,
        "label": "AMD64",
    },
    "armv7": {
        "asset_prefix": "mihomo-linux-armv7-",
        "elf_class": 1,
        "elf_machine": 40,
        "label": "ARMv7",
    },
}


def arch_spec(arch="arm64"):
    if arch not in ARCH_SPECS:
        raise ValueError(f"Unsupported OpenClash core architecture: {arch}")
    return ARCH_SPECS[arch]


def infer_arch_from_asset(asset):
    if isinstance(asset, str):
        for arch, spec in ARCH_SPECS.items():
            if asset.startswith(spec["asset_prefix"]):
                return arch
    return "arm64"


def extract_arch_lock(lock_data, arch="arm64"):
    """Support both legacy flat lock schema and multi-arch {'arches': {arch: ...}} schema."""
    if isinstance(lock_data, dict) and isinstance(lock_data.get("arches"), dict):
        if arch not in lock_data["arches"]:
            raise ValueError(f"OpenClash core lock missing architecture '{arch}'")
        entry = dict(lock_data["arches"][arch])
        entry.setdefault("repository", lock_data.get("repository", REPOSITORY))
        entry.setdefault("tag", lock_data.get("tag", ""))
        return entry
    return dict(lock_data)


def preserve_package_core(recipe):
    return device_assets.preserve_openclash_package_core(recipe)


def fetch(url, limit):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ZWRT-OpenWRT-CI", "Accept": "application/vnd.github+json"},
    )
    # Authenticate only the GitHub API, never release storage or raw content.
    # Unredirected headers are deliberately omitted by urllib on redirects.
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        request.add_unredirected_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(request, timeout=120) as response:
        data = response.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("OpenClash core download is empty or exceeds its size limit")
    return data


def validate_snapshot(snapshot, arch=None):
    resolved_arch = arch or infer_arch_from_asset(snapshot.get("asset"))
    spec = arch_spec(resolved_arch)
    if snapshot.get("repository") != REPOSITORY or not re.fullmatch(r"v\d+\.\d+\.\d+", snapshot.get("tag", "")):
        raise ValueError("OpenClash core must use a stable official Mihomo release")
    expected_asset = spec["asset_prefix"] + snapshot["tag"] + ".gz"
    if snapshot.get("asset") != expected_asset:
        raise ValueError(f"OpenClash core asset is not the intended Linux {spec['label']} binary")
    if not re.fullmatch(r"[a-f0-9]{64}", snapshot.get("sha256", "")):
        raise ValueError("OpenClash core requires an exact SHA-256")
    size = snapshot.get("size")
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE:
        raise ValueError("OpenClash core archive size is invalid")
    return dict(snapshot)


def resolve(lock, mode, arch="arm64"):
    spec = arch_spec(arch)
    if mode == "locked":
        return validate_snapshot(extract_arch_lock(lock, arch), arch=arch)
    if mode != "latest":
        raise ValueError("OpenClash core plugin mode must be locked or latest")
    # Resolve once. The download URL and digest below describe this exact asset,
    # even when another release is published while the firmware is building.
    release = json.loads(fetch("https://api.github.com/repos/" + REPOSITORY + "/releases/latest", 2 * 1024 * 1024))
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("OpenClash core release must be public and stable")
    tag = release.get("tag_name", "")
    name = spec["asset_prefix"] + tag + ".gz"
    assets = [item for item in release.get("assets", []) if item.get("name") == name]
    if len(assets) != 1:
        raise ValueError(f"OpenClash core release must contain one exact {spec['label']} gzip asset")
    asset = assets[0]
    digest = asset.get("digest") or ""
    if not digest.startswith("sha256:"):
        raise ValueError("OpenClash core release asset has no SHA-256 digest")
    return validate_snapshot(
        {
            "repository": REPOSITORY,
            "tag": tag,
            "asset": name,
            "size": asset.get("size"),
            "sha256": digest.removeprefix("sha256:"),
        },
        arch=arch,
    )


def unpack(archive, snapshot, arch=None):
    resolved_arch = arch or infer_arch_from_asset(snapshot.get("asset"))
    spec = arch_spec(resolved_arch)
    if len(archive) != snapshot["size"] or hashlib.sha256(archive).hexdigest() != snapshot["sha256"]:
        raise ValueError("OpenClash core archive size or SHA-256 differs from the resolved release")
    with gzip.GzipFile(fileobj=io.BytesIO(archive)) as stream:
        binary = stream.read(MAX_BINARY + 1)
    elf_class = spec["elf_class"]
    header_magic = b"\x7fELF" + bytes((elf_class, 1, 1))
    min_size = 64 if elf_class == 2 else 52
    if not min_size <= len(binary) <= MAX_BINARY or binary[:7] != header_magic:
        raise ValueError(f"OpenClash core is not a bounded little-endian ELF{32 * elf_class} binary")
    kind, machine, version = struct.unpack_from("<HHI", binary, 16)
    if kind not in (2, 3) or machine != spec["elf_machine"] or version != 1:
        raise ValueError(f"OpenClash core is not a Linux {spec['label']} executable")
    if elf_class == 2:
        offset = struct.unpack_from("<Q", binary, 32)[0]
        entry_size, count = struct.unpack_from("<HH", binary, 54)
        if count == 0 or entry_size != 56 or offset < 64 or offset + count * entry_size > len(binary):
            raise ValueError("OpenClash core has an invalid ELF program table")
        for index in range(count):
            header = struct.unpack_from("<IIQQQQQQ", binary, offset + index * entry_size)
            if header[0] == 3:
                raise ValueError("OpenClash core requires a dynamic loader; use the static official build")
            if header[2] + header[5] > len(binary):
                raise ValueError("OpenClash core has an invalid ELF segment")
    else:
        offset = struct.unpack_from("<I", binary, 28)[0]
        entry_size, count = struct.unpack_from("<HH", binary, 42)
        if count == 0 or entry_size != 32 or offset < 52 or offset + count * entry_size > len(binary):
            raise ValueError("OpenClash core has an invalid ELF32 program table")
        for index in range(count):
            header = struct.unpack_from("<IIIIIIII", binary, offset + index * entry_size)
            if header[0] == 3:
                raise ValueError("OpenClash core requires a dynamic loader; use the static official build")
            if header[1] + header[4] > len(binary):
                raise ValueError("OpenClash core has an invalid ELF32 segment")
    return binary


def append_compatibility_note(reports_dir, note):
    device_assets.append_compatibility_note(reports_dir, note)


def _device_profile(repo, device):
    path = Path(repo) / "Profiles" / f"{device}.json"
    if path.is_file():
        return profile_registry.load_profile(repo, device)
    # Allow minimal unit-test fixture repos that only place Profiles/openclash-core.lock.json.
    if device == "AP3000M":
        return {"openclash_arch": "arm64", "openclash_metadata_name": "ap3000m-core.json"}
    raise ValueError(f"Unsupported OpenClash core device: {device}")


def install(repo, tree, mode, device="AP3000M", reports=None, arch=None):
    profile = _device_profile(repo, device)
    resolved_arch = arch or profile_registry.openclash_arch(profile)
    spec = arch_spec(resolved_arch)
    if mode not in ("locked", "latest", "auto"):
        raise ValueError("OpenClash core plugin mode must be locked, latest or auto")
    metadata_name = profile_registry.openclash_metadata_name(device, profile)
    package = tree / "package/luci-app-openclash"
    if not (package / "Makefile").is_file() or not (package / "root/etc/config/openclash").is_file():
        raise ValueError("OpenClash package must be installed before adding its core")
    recipe = package / "Makefile"
    adapted_recipe = preserve_package_core(recipe.read_text(encoding="utf-8"))
    raw_lock = json.loads((repo / "Profiles/openclash-core.lock.json").read_bytes())
    lock_data = extract_arch_lock(raw_lock, resolved_arch)
    reports_dir = Path(reports or os.environ.get("WRT_BUILD_REPORTS") or (repo / "build-reports"))
    reports_dir.mkdir(parents=True, exist_ok=True)
    effective_mode = mode
    fallback_reason = None
    preview = replay(repo)
    expected = preview["mihomo"] if preview is not None else None
    if expected is not None:
        effective_mode = expected["mode"]
        if expected["requested_mode"] != mode or effective_mode not in ("locked", "latest") or (
            mode != "auto" and effective_mode != mode
        ):
            raise ValueError("OpenClash core preview mode differs")
        snapshot = validate_snapshot(
            {key: expected[key] for key in ("repository", "tag", "asset", "size", "sha256")},
            arch=resolved_arch,
        )
        if effective_mode == "locked" and any(snapshot[key] != lock_data[key] for key in snapshot):
            raise ValueError("OpenClash core preview differs from the committed lock")
        base = "https://github.com/" + REPOSITORY + "/releases/download/" + snapshot["tag"] + "/"
        binary = unpack(fetch(base + snapshot["asset"], MAX_ARCHIVE), snapshot, arch=resolved_arch)
        if mode == "auto" and effective_mode == "locked":
            fallback_reason = expected.get("fallback_reason")
            detail = f"预检中最新正式版校验未通过（{fallback_reason}），" if fallback_reason else "预检中最新正式版校验未通过，"
            append_compatibility_note(reports_dir, f"- OpenClash Mihomo 内核：{detail}按预检复用锁版本 `{snapshot['tag']}`。")
            print(f"{device} OpenClash core: replaying the preview's locked fallback {snapshot['tag']}", flush=True)
    elif mode == "auto":
        try:
            snapshot = resolve(raw_lock, "latest", arch=resolved_arch)
            base = "https://github.com/" + REPOSITORY + "/releases/download/" + snapshot["tag"] + "/"
            binary = unpack(fetch(base + snapshot["asset"], MAX_ARCHIVE), snapshot, arch=resolved_arch)
            effective_mode = "latest"
        except (ValueError, OSError) as exc:
            reason = str(exc).strip() or exc.__class__.__name__
            fallback_reason = reason
            print(
                f"::warning::{device} OpenClash core: latest release incompatible ({reason}); "
                f"falling back to locked {lock_data.get('tag')}",
                flush=True,
            )
            snapshot = resolve(raw_lock, "locked", arch=resolved_arch)
            base = "https://github.com/" + REPOSITORY + "/releases/download/" + snapshot["tag"] + "/"
            binary = unpack(fetch(base + snapshot["asset"], MAX_ARCHIVE), snapshot, arch=resolved_arch)
            effective_mode = "locked"
            append_compatibility_note(
                reports_dir,
                f"- OpenClash Mihomo 内核：最新正式版校验未通过（{reason}），已自动回退至锁版本 `{snapshot['tag']}`。",
            )
    else:
        snapshot = resolve(raw_lock, mode, arch=resolved_arch)
        base = "https://github.com/" + REPOSITORY + "/releases/download/" + snapshot["tag"] + "/"
        binary = unpack(fetch(base + snapshot["asset"], MAX_ARCHIVE), snapshot, arch=resolved_arch)
    license_url = "https://raw.githubusercontent.com/" + REPOSITORY + "/" + snapshot["tag"] + "/LICENSE"
    license_text = fetch(license_url, 128 * 1024)
    record = {
        "schema": 1,
        "arch": resolved_arch,
        "mode": effective_mode,
        "requested_mode": mode,
        **snapshot,
        "binary_sha256": hashlib.sha256(binary).hexdigest(),
        "binary_size": len(binary),
        "elf_machine": spec["elf_machine"],
        "static": True,
        "source": "https://github.com/" + REPOSITORY + "/tree/" + snapshot["tag"],
        "source_archive": "https://github.com/" + REPOSITORY + "/archive/refs/tags/" + snapshot["tag"] + ".tar.gz",
        "license_url": license_url,
        "license_sha256": hashlib.sha256(license_text).hexdigest(),
    }
    if fallback_reason is not None:
        record["fallback_reason"] = fallback_reason
    if expected is not None and record != expected:
        raise ValueError("OpenClash core binary or license differs from the verified preview")
    device_assets.write_text(recipe, adapted_recipe)
    core = package / "root/etc/openclash/core/clash_meta"
    core.parent.mkdir(parents=True, exist_ok=True)
    core.write_bytes(binary)
    core.chmod(0o755)
    share = package / "root/usr/share/openclash"
    share.mkdir(parents=True, exist_ok=True)
    (share / "mihomo-LICENSE").write_bytes(license_text)
    metadata = json.dumps(record, indent=2) + "\n"
    device_assets.write_text(share / metadata_name, metadata)
    keep = package / "root/lib/upgrade/keep.d/luci-app-openclash"
    device_assets.write_text(keep, "/etc/openclash/\n")
    device_assets.write_text(reports_dir / "openclash-core.json", metadata)
    print(
        f"{device} OpenClash core: {effective_mode} {snapshot['tag']} {spec['label']} static SHA256={record['binary_sha256']}",
        flush=True,
    )
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    parser.add_argument("--tree", type=Path, default=Path.cwd())
    parser.add_argument("--mode", choices=("locked", "latest", "auto"), default=os.environ.get("WRT_PLUGIN_MODE", "locked"))
    parser.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    parser.add_argument("--arch", choices=tuple(ARCH_SPECS), default=None)
    parser.add_argument("--reports", type=Path, default=None)
    args = parser.parse_args()
    install(args.repo.resolve(), args.tree.resolve(), args.mode, args.device, args.reports, arch=args.arch)


if __name__ == "__main__":
    main()
