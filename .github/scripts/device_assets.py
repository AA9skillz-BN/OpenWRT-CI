#!/usr/bin/env python3
"""Profile-driven runtime overlay, sysupgrade keeps, base-files staging, and ZWRT OTA asset packaging."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile

import profile_registry

OPENCLASH_PRESERVE_CORE = "\n# Preserve the verified, already stripped official Mihomo ELF bytes.\nRSTRIP:=:\n"
OPENCLASH_ANCHOR = "\ninclude $(INCLUDE_DIR)/package.mk\n"
OPENCLASH_RSTRIP_RE = re.compile(r"(?m)^\s*(?:override\s+)?RSTRIP\s*[:?+]?=")


def write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def append_compatibility_note(reports_dir, note):
    compat = Path(reports_dir) / "compatibility.txt"
    existing = compat.read_text(encoding="utf-8") if compat.exists() else ""
    if note not in existing:
        write_text(compat, existing + note.rstrip("\n") + "\n")


def preserve_openclash_package_core(recipe):
    original = recipe.replace(OPENCLASH_PRESERVE_CORE, "")
    if original.count(OPENCLASH_ANCHOR) != 1 or OPENCLASH_RSTRIP_RE.search(original):
        raise ValueError("OpenClash package strip rules changed; review before installing its core")
    return original.replace(OPENCLASH_ANCHOR, OPENCLASH_ANCHOR + OPENCLASH_PRESERVE_CORE)


def _extract_sysupgrade_from_tar_bytes(data):
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                norm = member.name.lstrip("./")
                if norm == "etc/sysupgrade.conf":
                    return tf.extractfile(member).read().decode("utf-8", errors="replace")
                if norm in ("data.tar.gz", "data.tar.xz", "data.tar.zst", "data.tar"):
                    inner = tf.extractfile(member).read()
                    found = _extract_sysupgrade_from_tar_bytes(inner)
                    if found is not None:
                        return found
    except (tarfile.TarError, OSError):
        return None
    return None


def _extract_data_tar_from_ar(data):
    if not data.startswith(b"!<arch>\n"):
        return None
    pos = 8
    while pos + 60 <= len(data):
        header = data[pos:pos + 60]
        name = header[:16].decode("ascii", errors="ignore").strip().rstrip("/")
        size_str = header[48:58].decode("ascii", errors="ignore").strip()
        try:
            size = int(size_str)
        except ValueError:
            return None
        pos += 60
        payload = data[pos:pos + size]
        pos += size + (size % 2)
        if name.startswith("data.tar"):
            return payload
    return None


def extract_base_files_sysupgrade(ib_dir):
    """Extract upstream /etc/sysupgrade.conf from ImageBuilder's base-files package, if available."""
    if ib_dir is None:
        return None
    ib_dir = Path(ib_dir)
    pkg_dirs = [ib_dir / "packages", ib_dir / "bin"]
    candidates = []
    for root in pkg_dirs:
        if root.is_dir():
            for pattern in ("base-files_*.ipk", "base-files-*.apk"):
                candidates.extend(sorted(root.rglob(pattern)))
    for pkg in candidates:
        raw = pkg.read_bytes()
        found = _extract_sysupgrade_from_tar_bytes(raw)
        if found is not None:
            return found
        ar_data = _extract_data_tar_from_ar(raw)
        if ar_data is not None:
            found = _extract_sysupgrade_from_tar_bytes(ar_data)
            if found is not None:
                return found
    return None


def write_sysupgrade_conf(path, keeps, base_text=None, header_label="ZWRT"):
    """Preserve existing/baseline sysupgrade.conf lines and append missing device keeps."""
    path = Path(path)
    if base_text is not None:
        raw = base_text
    elif path.is_file():
        raw = path.read_text(encoding="utf-8")
    else:
        raw = ""
    lines = raw.splitlines()
    existing = set(lines)
    added = [entry for entry in keeps if entry not in existing]
    if not lines:
        lines = [f"## {header_label} preserved paths across sysupgrade/OTA"]
    lines.extend(added)
    write_text(path, "\n".join(lines) + "\n")
    if os.name != "nt":
        path.chmod(0o644)


def stage_overlay(
    repo,
    target_root,
    tag,
    *,
    profile_name="AP3000M",
    include_inline_packages=True,
    clean=False,
    base_sysupgrade=None,
):
    """Stage repo-sourced runtime files, rc.d links, build tag, and sysupgrade.conf for any device profile."""
    repo = Path(repo)
    target_root = Path(target_root)
    profile = profile_registry.load_profile(repo, profile_name)
    inline_prefixes = tuple(
        pkg.rstrip("/") + "/" for pkg in profile.get("inline_packages", ())
    )

    if clean and target_root.exists():
        for child in target_root.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    target_root.mkdir(parents=True, exist_ok=True)

    staged = []
    for item in profile.get("required_files", ()):
        source_rel = item.get("source")
        if not source_rel:
            continue
        if not include_inline_packages and inline_prefixes and source_rel.startswith(inline_prefixes):
            continue
        src = repo / source_rel
        if not src.is_file():
            raise FileNotFoundError(f"Missing required {profile_name} source file: {src}")
        dst = target_root / item["path"].lstrip("/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if os.name != "nt":
            dst.chmod(0o755 if item.get("executable") else 0o644)
        staged.append(item["path"])

    for pair in profile.get("rc_symlinks", ()):
        rel_link, target = pair
        link_path = target_root / rel_link
        link_path.parent.mkdir(parents=True, exist_ok=True)
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        if os.name == "nt":
            write_text(link_path, target + "\n")
        else:
            os.symlink(target, link_path)

    tag_file = target_root / profile["build_tag_file"].lstrip("/")
    write_text(tag_file, tag.strip() + "\n")
    if os.name != "nt":
        tag_file.chmod(0o644)

    keeps = profile.get("sysupgrade_keep", ())
    if keeps or base_sysupgrade is not None:
        write_sysupgrade_conf(
            target_root / "etc/sysupgrade.conf",
            keeps,
            base_text=base_sysupgrade,
            header_label=profile_name,
        )
    return staged


def stage_base_files(repo, tree, tag, *, profile_name="AP3000M"):
    """Install device runtime files into package/base-files/files and any optional inline packages."""
    repo = Path(repo)
    tree = Path(tree)
    profile = profile_registry.load_profile(repo, profile_name)
    bf = tree / "package/base-files/files"
    staged = stage_overlay(
        repo,
        bf,
        tag,
        profile_name=profile_name,
        include_inline_packages=False,
        clean=False,
    )

    # Remove retired legacy paths if present in base-files tree.
    for retired in profile.get("legacy_base_cleanup", ()):
        p = bf / retired.lstrip("/")
        if p.exists() or p.is_symlink():
            p.unlink()

    for rel_pkg in profile.get("inline_packages", ()):
        pkg_src = repo / rel_pkg
        if not pkg_src.is_dir():
            raise FileNotFoundError(f"Missing required inline package: {pkg_src}")
        pkg_dst = tree / "package" / pkg_src.name
        if pkg_dst.exists():
            shutil.rmtree(pkg_dst)
        shutil.copytree(pkg_src, pkg_dst)
    return staged


def write_ota_update_assets(repo, upload_dir, tag, name="AP3000M", *, ota_source=None):
    """Emit standalone zwrt-ota client + update metadata JSON into upload_dir for any enabled ZWRT profile."""
    profile = profile_registry.load_profile(repo, name)
    if not profile.get("ota", {}).get("enabled", True):
        return None, None
    upload_dir = Path(upload_dir)
    if ota_source is None:
        raise FileNotFoundError("ota_source is required to package standalone zwrt-ota assets")
    source = Path(ota_source)
    candidates = (
        (source / "root/usr/sbin/zwrt-ota", source / "root/usr/share/zwrt-ota/runtime-abi"),
        (source / "usr/sbin/zwrt-ota", source / "usr/share/zwrt-ota/runtime-abi"),
    )
    script_path = abi_path = None
    for sp, ap in candidates:
        if sp.is_file() and ap.is_file():
            script_path, abi_path = sp, ap
            break
    if script_path is None or abi_path is None:
        raise FileNotFoundError(f"Missing zwrt-ota script or runtime-abi under {source}")

    abi = abi_path.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+", abi):
        raise ValueError(f"invalid OTA runtime ABI: {abi!r}")
    script = script_path.read_bytes()
    ota_dst = upload_dir / "zwrt-ota"
    ota_dst.write_bytes(script)
    metadata = {
        "schema": 1,
        "model": "zwrt",
        "runtime_abi": abi,
        "tag": tag,
        "asset": "zwrt-ota",
        "size": len(script),
        "sha256": hashlib.sha256(script).hexdigest(),
        "requires": ["curl", "jq", "sha256sum", "sysupgrade", "flock"],
    }
    meta_dst = upload_dir / "zwrt-ota-update.json"
    write_text(meta_dst, json.dumps(metadata, indent=2) + "\n")
    return ota_dst, meta_dst


PLUGIN_EXEC_PREFIXES = (
    "/etc/init.d/",
    "/etc/uci-defaults/",
    "/usr/bin/",
    "/usr/sbin/",
    "/www/cgi-bin/",
)


def expand_plugin_root_files(tree, spec):
    """Expand a plugin source directory (root/, htdocs/, ucode/) into required_files entries."""
    tree = Path(tree)
    build_root = spec["build_root"].strip("/")
    pkg_dir = tree / build_root
    if not pkg_dir.is_dir():
        raise FileNotFoundError(f"Missing plugin build_root directory: {pkg_dir}")

    exclude = set(spec.get("exclude_paths") or ())
    force_exec = set(spec.get("executable_paths") or ())
    force_non_exec = set(spec.get("non_executable_paths") or ())
    menu_path = spec.get("menu_path")
    luci_view_entry = spec.get("luci_view_entry")
    luci_view_root = spec.get("luci_view_build_root") or f"{build_root}/htdocs/luci-static/resources/view"

    entries = []
    for subdir, target_prefix in (
        ("root", "/"),
        ("htdocs", "/www/"),
        ("ucode", "/usr/share/ucode/luci/"),
    ):
        base = pkg_dir / subdir
        if not base.is_dir():
            continue
        for file in sorted(base.rglob("*")):
            if not file.is_file() or file.is_symlink():
                continue
            rel_parts = file.relative_to(base).parts
            if any(part.startswith(".") or part == "__pycache__" for part in rel_parts):
                continue
            rel_posix = Path(*rel_parts).as_posix()
            target_path = target_prefix + rel_posix
            if target_path in exclude:
                continue
            item = {
                "path": target_path,
                "build_source": f"{build_root}/{subdir}/{rel_posix}",
            }
            if target_path not in force_non_exec and (
                target_path in force_exec
                or target_path.startswith(PLUGIN_EXEC_PREFIXES)
                or (os.name != "nt" and bool(file.stat().st_mode & 0o111))
            ):
                item["executable"] = True
            if menu_path and target_path == menu_path and luci_view_entry:
                item["luci_view_entry"] = luci_view_entry
                item["luci_view_build_root"] = luci_view_root
            entries.append(item)
    return entries


def resolve_required_files(profile, tree=None):
    """Merge explicit required_files with auto-expanded required_plugin_roots (or menu gates when tree is None)."""
    items = [dict(item) for item in profile.get("required_files", ())]
    seen = {item["path"] for item in items}
    for spec in profile.get("required_plugin_roots") or ():
        if tree is not None:
            for item in expand_plugin_root_files(tree, spec):
                if item["path"] not in seen:
                    items.append(item)
                    seen.add(item["path"])
        elif spec.get("menu_path") and spec["menu_path"] not in seen:
            entry = {"path": spec["menu_path"]}
            if spec.get("luci_view_entry"):
                entry["luci_view_entry"] = spec["luci_view_entry"]
            items.append(entry)
            seen.add(entry["path"])
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bf = sub.add_parser("stage-base-files")
    p_bf.add_argument("--profile", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_bf.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    p_bf.add_argument("--tree", type=Path, default=Path.cwd())
    p_bf.add_argument("--tag", default=os.environ.get("WRT_RELEASE_TAG", ""))

    p_ov = sub.add_parser("stage-overlay")
    p_ov.add_argument("--profile", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_ov.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    p_ov.add_argument("--overlay", type=Path, required=True)
    p_ov.add_argument("--tag", default=os.environ.get("WRT_RELEASE_TAG", ""))
    p_ov.add_argument("--ib-dir", type=Path, default=None)
    p_ov.add_argument("--clean", action="store_true")

    args = parser.parse_args()
    if not args.tag.strip():
        raise SystemExit("missing release tag")
    if args.cmd == "stage-base-files":
        staged = stage_base_files(
            args.repo.resolve(),
            args.tree.resolve(),
            args.tag.strip(),
            profile_name=args.profile,
        )
        print(f"==> [{args.profile}] 已投放 {len(staged)} 个运行时文件、rc.d 软链与 sysupgrade.conf（标签 {args.tag.strip()}）")
    elif args.cmd == "stage-overlay":
        base_sysupgrade = extract_base_files_sysupgrade(args.ib_dir)
        staged = stage_overlay(
            args.repo.resolve(),
            args.overlay.resolve(),
            args.tag.strip(),
            profile_name=args.profile,
            clean=args.clean,
            base_sysupgrade=base_sysupgrade,
        )
        print(f"==> [{args.profile}] 已准备 {len(staged)} 个覆盖文件到 {args.overlay}（标签 {args.tag.strip()}）")


if __name__ == "__main__":
    main()
