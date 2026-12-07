#!/usr/bin/env python3
"""L2 Official SDK + ImageBuilder track (5-8 min builds) for upstream-supported ZWRT devices."""
import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import urllib.request

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import device_assets
import profile_registry

SHA256_LINE_RE = re.compile(r"^([0-9a-f]{64}) [ *]([^\s/]+)$")
MANIFEST_SKIP = {"kernel", "libc", "libgcc1", "libpthread", "librt"}


def _load_repack():
    spec = importlib.util.spec_from_file_location("_sdk_ib_repack", Path(__file__).with_name("device-repack.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fetch_text(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "ZWRT-SDK-IB-CI"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def parse_sha256sums(text):
    """Parse upstream OpenWrt/ImmortalWrt sha256sums file into {filename: sha256}."""
    entries = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = SHA256_LINE_RE.fullmatch(line)
        if not match:
            raise ValueError(f"Malformed sha256sums line: {line!r}")
        digest, filename = match.groups()
        if filename in entries:
            raise ValueError(f"Duplicate filename in sha256sums: {filename}")
        entries[filename] = digest
    if not entries:
        raise ValueError("Upstream sha256sums contains no valid entries")
    return entries


def resolve_official_archives(profile, sha256sums_text, *, release_version=None, mirror_base=None):
    """Locate exact official SDK and ImageBuilder archives & SHA-256 digests from sha256sums."""
    sdk_cfg = profile.get("sdk_ib") or {}
    version = release_version or sdk_cfg.get("release_version")
    if not version:
        raise ValueError("SDK-IB build requires release_version (in workflow input or profile.sdk_ib)")
    target, subtarget = profile_registry.target_subtarget(profile)
    base = (mirror_base or sdk_cfg.get("mirror_base") or "https://downloads.immortalwrt.org").rstrip("/")
    base_url = sdk_cfg.get("release_url") or f"{base}/releases/{version}/targets/{target}/{subtarget}"
    base_url = base_url.rstrip("/")

    sums = parse_sha256sums(sha256sums_text)
    sdk_glob = sdk_cfg.get("sdk_glob", "*-sdk-*.tar.*")
    ib_glob = sdk_cfg.get("ib_glob", "*-imagebuilder-*.tar.*")

    sdk_matches = sorted(name for name in sums if fnmatch.fnmatch(name, sdk_glob))
    ib_matches = sorted(name for name in sums if fnmatch.fnmatch(name, ib_glob))
    if len(sdk_matches) != 1:
        raise ValueError(f"Expected 1 SDK archive matching {sdk_glob!r}, found {sdk_matches}")
    if len(ib_matches) != 1:
        raise ValueError(f"Expected 1 ImageBuilder archive matching {ib_glob!r}, found {ib_matches}")

    sdk_name = sdk_matches[0]
    ib_name = ib_matches[0]
    return {
        "schema": 1,
        "distro": sdk_cfg.get("distro", "immortalwrt"),
        "version": version,
        "target": target,
        "subtarget": subtarget,
        "base_url": base_url,
        "sdk": {
            "filename": sdk_name,
            "url": f"{base_url}/{sdk_name}",
            "sha256": sums[sdk_name],
        },
        "imagebuilder": {
            "filename": ib_name,
            "url": f"{base_url}/{ib_name}",
            "sha256": sums[ib_name],
        },
    }


def sha256_file(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def verify_file_sha256(path, expected):
    actual = sha256_file(path)
    if actual != expected:
        raise ValueError(f"SHA-256 mismatch for {Path(path).name}: expected {expected}, got {actual}")
    return actual


def download_and_verify(url, dest, expected_sha256):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and sha256_file(dest) == expected_sha256:
        print(f"Reusing cached verified archive: {dest.name}", flush=True)
        return dest
    tmp = dest.with_name(dest.name + ".tmp")
    req = urllib.request.Request(url, headers={"User-Agent": "ZWRT-SDK-IB-CI"})
    with urllib.request.urlopen(req, timeout=300) as resp, tmp.open("wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 1024)
    try:
        verify_file_sha256(tmp, expected_sha256)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    tmp.replace(dest)
    print(f"Downloaded and verified {dest.name} (sha256={expected_sha256[:16]}...)", flush=True)
    return dest


def resolve_compile_targets(repo, profile):
    """Determine SDK package targets to compile from profile.sdk_ib.compile_packages or packages.lock."""
    sdk_cfg = profile.get("sdk_ib") or {}
    if sdk_cfg.get("compile_packages"):
        return list(sdk_cfg["compile_packages"])
    locks = json.loads((Path(repo) / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    targets = []
    seen = set()
    for key in profile.get("packages", ()):
        entry = locks.get(key)
        if not entry:
            continue
        subdirs = entry.get("subdirectories") or ([entry["subdirectory"]] if entry.get("subdirectory") else [entry["directory"]])
        for name in subdirs:
            if name not in seen:
                seen.add(name)
                targets.append(name)
    return targets


def collect_sdk_packages(sdk_dir, ib_packages_dir):
    """Copy compiled .ipk/.apk artifacts from SDK bin/packages/ into ImageBuilder packages/."""
    sdk_bin = Path(sdk_dir) / "bin/packages"
    ib_pkgs = Path(ib_packages_dir)
    ib_pkgs.mkdir(parents=True, exist_ok=True)
    copied = []
    if not sdk_bin.is_dir():
        return copied
    for pkg in sorted(sdk_bin.rglob("*")):
        if pkg.is_file() and pkg.suffix in (".ipk", ".apk"):
            dst = ib_pkgs / pkg.name
            shutil.copy2(pkg, dst)
            copied.append(pkg.name)
    return copied


def build_package_list(profile, *, ib_defaults=None, extra_packages=""):
    """Construct ImageBuilder PACKAGES specification from profile declarations and extra overrides."""
    sdk_cfg = profile.get("sdk_ib") or {}
    raw_items = [
        *profile.get("required_packages", ()),
        *sdk_cfg.get("extra_packages", ()),
        *extra_packages.split(),
    ]
    explicit_exclusions = []
    included = []
    seen_inc = set()
    seen_exc = set()

    for item in (*sdk_cfg.get("excluded_packages", ()), *raw_items):
        token = item.strip()
        if not token:
            continue
        if token.startswith("-"):
            name = token[1:]
            if name and name not in seen_exc:
                seen_exc.add(name)
                explicit_exclusions.append(f"-{name}")
        elif token not in MANIFEST_SKIP and token not in seen_inc:
            seen_inc.add(token)
            included.append(token)

    if "dnsmasq-full" in seen_inc:
        for replaced in ("dnsmasq", "dnsmasq-dhcpv6"):
            if replaced not in seen_inc and replaced not in seen_exc:
                seen_exc.add(replaced)
                explicit_exclusions.append(f"-{replaced}")

    for pkg in ib_defaults or ():
        if pkg not in seen_inc and pkg not in MANIFEST_SKIP and pkg not in seen_exc:
            seen_exc.add(pkg)
            explicit_exclusions.append(f"-{pkg}")

    return [*explicit_exclusions, *included]


def package_release(
    repo,
    profile_name,
    ib_dir,
    upload_dir,
    reports_dir,
    tag,
    *,
    sdk_dir=None,
    overlay_dir=None,
    manifest_info=None,
    ci_commit="",
    packages_file=None,
):
    """Verify ImageBuilder output and stage release assets, OTA metadata, sha256sums, and release notes."""
    repo = Path(repo)
    ib_dir = Path(ib_dir)
    upload_dir = Path(upload_dir)
    reports_dir = Path(reports_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    profile = profile_registry.load_profile(repo, profile_name)
    target, subtarget = profile_registry.target_subtarget(profile)
    target_dir = ib_dir / "bin/targets" / target / subtarget
    image_device = profile["image_device"]
    image_glob = profile.get("image_glob") or f"*{image_device}*sysupgrade*"
    images = sorted(p for p in target_dir.glob(image_glob) if p.is_file())
    if len(images) != 1:
        raise ValueError(f"Expected 1 sysupgrade image matching {image_glob!r} in {target_dir}, found {images}")
    image = images[0]

    manifests = sorted(target_dir.glob(f"*{image_device}*.manifest")) or sorted(target_dir.glob("*.manifest"))
    if not manifests:
        raise ValueError(f"Missing manifest in {target_dir}")
    manifest = manifests[0]

    repack = _load_repack()
    fwtool = ib_dir / "staging_dir/host/bin/fwtool"
    repack.verify_repacked_image(
        repo,
        image,
        tag,
        device=profile_name,
        manifest_path=manifest,
        fwtool_path=fwtool if fwtool.is_file() else None,
        overlay_dir=overlay_dir,
    )

    info = manifest_info or {}
    distro = info.get("distro", "immortalwrt")
    version = info.get("version", "release")
    date_str = os.environ.get("WRT_DATE", "sdkib")
    base_name = image.name
    if base_name.endswith(".img.gz"):
        stem, ext = base_name[:-7], ".img.gz"
    else:
        stem, ext = image.stem, image.suffix or ".bin"
    out_img = upload_dir / f"{stem}-{distro}-{version}-{date_str}{ext}"
    shutil.copy2(image, out_img)
    shutil.copy2(manifest, upload_dir / manifest.name)

    cfg_src = ib_dir / ".config"
    if not cfg_src.is_file() and packages_file and Path(packages_file).is_file():
        cfg_src = Path(packages_file)
    if cfg_src.is_file():
        shutil.copy2(cfg_src, upload_dir / f"Config-{tag}.txt")
    else:
        device_assets.write_text(upload_dir / f"Config-{tag}.txt", f"# SDK-IB build {tag}\n")

    if ci_commit:
        device_assets.write_text(upload_dir / "ci-commit.txt", ci_commit.strip() + "\n")

    if profile.get("ota", {}).get("enabled", True):
        ota_candidates = []
        if sdk_dir is not None:
            ota_candidates.append(Path(sdk_dir) / "package/luci-app-zwrt-ota")
        if overlay_dir is not None:
            ota_candidates.append(Path(overlay_dir))
        for cand in ota_candidates:
            if (cand / "root/usr/sbin/zwrt-ota").is_file() or (cand / "usr/sbin/zwrt-ota").is_file():
                device_assets.write_ota_update_assets(repo, upload_dir, tag, name=profile_name, ota_source=cand)
                break

    for fname in ("packages.lock.json", "plugin-resolution.json", "sdk-ib-manifest.json", "compatibility.txt"):
        src = reports_dir / fname
        if src.is_file():
            shutil.copy2(src, upload_dir / fname)

    files = [p for p in sorted(upload_dir.iterdir(), key=lambda p: p.name) if p.is_file() and p.name != "sha256sums"]
    sums = [f"{sha256_file(p)}  {p.name}" for p in files]
    device_assets.write_text(upload_dir / "sha256sums", "\n".join(sums) + "\n")

    model = profile_registry.model_id(profile_name, profile)
    notes = (
        f"<!-- firmware-model: {model} -->\n"
        f"**ZWRT · {profile['title']} 单机型固件（官方 SDK + ImageBuilder 轨道）**\n\n"
        f"设备：`{profile['supported_device']}`\n\n"
        f"{profile.get('release_note', '')}\n\n"
        f"官方基线：`{distro}` `{version}`（`{target}/{subtarget}`）\n\n"
        f"提交：`{ci_commit[:12]}`\n\n"
        "附件含 sysupgrade、包配置清单、manifest、SHA-256 校验和及插件/SDK 归档版本记录。\n"
    )
    compat = reports_dir / "compatibility.txt"
    if compat.is_file():
        notes += "\n构建兼容处理：\n\n" + compat.read_text(encoding="utf-8") + "\n"
    device_assets.write_text(reports_dir / "release-notes.md", notes)
    return out_img


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_res = sub.add_parser("resolve")
    p_res.add_argument("--profile", required=True)
    p_res.add_argument("--repo", type=Path, default=Path.cwd())
    p_res.add_argument("--version", default="")
    p_res.add_argument("--mirror-base", default="")
    p_res.add_argument("--out", type=Path, required=True)

    p_fetch = sub.add_parser("fetch")
    p_fetch.add_argument("--manifest", type=Path, required=True)
    p_fetch.add_argument("--cache-dir", type=Path, required=True)
    p_fetch.add_argument("--sdk-dir", type=Path, required=True)
    p_fetch.add_argument("--ib-dir", type=Path, required=True)

    p_prep = sub.add_parser("prepare-packages")
    p_prep.add_argument("--profile", required=True)
    p_prep.add_argument("--repo", type=Path, default=Path.cwd())
    p_prep.add_argument("--sdk-dir", type=Path, required=True)
    p_prep.add_argument("--ib-dir", type=Path, required=True)
    p_prep.add_argument("--extra-packages", default="")
    p_prep.add_argument("--packages-out", type=Path, required=True)
    p_prep.add_argument("--compile-targets-out", type=Path, default=None)

    p_pkg = sub.add_parser("package")
    p_pkg.add_argument("--profile", required=True)
    p_pkg.add_argument("--repo", type=Path, default=Path.cwd())
    p_pkg.add_argument("--ib-dir", type=Path, required=True)
    p_pkg.add_argument("--sdk-dir", type=Path, default=None)
    p_pkg.add_argument("--overlay-dir", type=Path, default=None)
    p_pkg.add_argument("--upload-dir", type=Path, required=True)
    p_pkg.add_argument("--reports-dir", type=Path, required=True)
    p_pkg.add_argument("--manifest", type=Path, default=None)
    p_pkg.add_argument("--packages-file", type=Path, default=None)
    p_pkg.add_argument("--tag", required=True)
    p_pkg.add_argument("--ci-commit", default=os.environ.get("GITHUB_SHA", ""))

    args = parser.parse_args()
    if args.cmd == "resolve":
        profile = profile_registry.load_profile(args.repo, args.profile)
        sdk_cfg = profile.get("sdk_ib") or {}
        version = args.version or sdk_cfg.get("release_version")
        target, subtarget = profile_registry.target_subtarget(profile)
        base = (args.mirror_base or sdk_cfg.get("mirror_base") or "https://downloads.immortalwrt.org").rstrip("/")
        base_url = (sdk_cfg.get("release_url") or f"{base}/releases/{version}/targets/{target}/{subtarget}").rstrip("/")
        sums_text = fetch_text(f"{base_url}/sha256sums")
        resolved = resolve_official_archives(
            profile,
            sums_text,
            release_version=version,
            mirror_base=base,
        )
        device_assets.write_text(args.out, json.dumps(resolved, indent=2) + "\n")
        cache_key = (
            f"sdk-ib-v1-{target}-{subtarget}-"
            f"{resolved['sdk']['sha256'][:16]}-{resolved['imagebuilder']['sha256'][:16]}"
        )
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(f"cache_key={cache_key}\n")
                fh.write(f"image_device={profile['image_device']}\n")
                fh.write(f"version={resolved['version']}\n")
                fh.write(f"distro={resolved['distro']}\n")
        print(f"Resolved {args.profile} SDK+IB: {resolved['sdk']['filename']} + {resolved['imagebuilder']['filename']}")
    elif args.cmd == "fetch":
        info = json.loads(args.manifest.read_text(encoding="utf-8"))
        sdk_tar = download_and_verify(info["sdk"]["url"], args.cache_dir / info["sdk"]["filename"], info["sdk"]["sha256"])
        ib_tar = download_and_verify(
            info["imagebuilder"]["url"],
            args.cache_dir / info["imagebuilder"]["filename"],
            info["imagebuilder"]["sha256"],
        )
        for tar_path, dest in ((sdk_tar, args.sdk_dir), (ib_tar, args.ib_dir)):
            if dest.exists():
                shutil.rmtree(dest)
            dest.mkdir(parents=True)
            subprocess.run(["tar", "-xf", str(tar_path), "-C", str(dest), "--strip-components=1"], check=True)
        print(f"Extracted verified SDK -> {args.sdk_dir} and ImageBuilder -> {args.ib_dir}")
    elif args.cmd == "prepare-packages":
        profile = profile_registry.load_profile(args.repo, args.profile)
        if args.compile_targets_out is not None:
            targets = resolve_compile_targets(args.repo, profile)
            device_assets.write_text(args.compile_targets_out, "\n".join(targets) + ("\n" if targets else ""))
        copied = collect_sdk_packages(args.sdk_dir, args.ib_dir / "packages")
        repack = _load_repack()
        ib_info = subprocess.check_output(
            ["make", "--no-print-directory", "-C", str(args.ib_dir), "info"],
            text=True,
            encoding="utf-8",
        )
        ib_defaults = repack.default_packages_from_ib_info(ib_info)
        pkgs = build_package_list(profile, ib_defaults=ib_defaults, extra_packages=args.extra_packages)
        device_assets.write_text(args.packages_out, " ".join(pkgs) + "\n")
        print(f"Collected {len(copied)} SDK packages and built {len(pkgs)} ImageBuilder package specs.")
    elif args.cmd == "package":
        info = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest and args.manifest.is_file() else None
        out_img = package_release(
            args.repo,
            args.profile,
            args.ib_dir,
            args.upload_dir,
            args.reports_dir,
            args.tag,
            sdk_dir=args.sdk_dir,
            overlay_dir=args.overlay_dir,
            manifest_info=info,
            ci_commit=args.ci_commit,
            packages_file=args.packages_file,
        )
        print(f"Packaged verified SDK-IB firmware: {out_img.name}")


if __name__ == "__main__":
    main()
