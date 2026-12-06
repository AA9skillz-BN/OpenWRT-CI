#!/usr/bin/env python3
"""Single source of truth for AP3000M runtime overlay, sysupgrade keeps, and OTA update packaging."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import tarfile

SYSUPGRADE_KEEP = (
    "/etc/ap3000m-pending",
    "/etc/ap3000m-result",
    "/etc/ap3000m-backups",
    "/etc/ap3000m-ota-post.sh",
    "/etc/ap3000m-ota-post.pending",
    "/etc/ap3000m-ota-post.log",
    "/etc/ap3000m-openbox-tune.state",
    "/opt/open-box",
    "/etc/init.d/openbox",
    "/etc/init.d/openbox-panel",
    "/etc/rc.d/S98openbox-panel",
    "/etc/rc.d/S99openbox",
    "/usr/share/luci/menu.d/luci-app-openbox.json",
    "/usr/share/rpcd/acl.d/luci-app-openbox.json",
    "/www/luci-static/resources/view/openbox",
)

RC_SYMLINKS = (
    ("etc/rc.d/S90ap3000m-fm350-usb-compat", "../init.d/ap3000m-fm350-usb-compat"),
    ("etc/rc.d/S94ap3000m-fm350-prepare", "../init.d/ap3000m-fm350-prepare"),
    ("etc/rc.d/S99ap3000m-ota-boot", "../init.d/ap3000m-ota-boot"),
)

LUCI_OTA_PREFIX = "Scripts/AP3000M/luci-app-ap3000m-ota/"
LUCI_DASH_PREFIX = "Scripts/AP3000M/luci-app-ap3000m-dash/"
LUCI_ZWRT_PREFIX = "Scripts/AP3000M/luci-theme-zwrt/"
PACKAGE_OWNED_PREFIXES = (LUCI_OTA_PREFIX, LUCI_DASH_PREFIX, LUCI_ZWRT_PREFIX)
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


def verify_ota_rendered(repo):
    script = Path(repo) / ".github/scripts/render-ota.py"
    if not script.is_file():
        return
    spec = importlib.util.spec_from_file_location("_ap3000m_render_ota", script)
    render_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(render_mod)
    for path, content in render_mod.render():
        if not path.is_file() or content != path.read_bytes():
            raise ValueError(
                f"{path.relative_to(Path(repo))} differs from its template; run python3 .github/scripts/render-ota.py"
            )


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


def write_sysupgrade_conf(path, base_text=None):
    """Preserve existing/baseline sysupgrade.conf lines and append missing AP3000M keeps."""
    path = Path(path)
    if base_text is not None:
        raw = base_text
    elif path.is_file():
        raw = path.read_text(encoding="utf-8")
    else:
        raw = ""
    lines = raw.splitlines()
    existing = set(lines)
    added = [entry for entry in SYSUPGRADE_KEEP if entry not in existing]
    if not lines:
        lines = ["## AP3000M preserved paths across sysupgrade/OTA"]
    lines.extend(added)
    write_text(path, "\n".join(lines) + "\n")
    if os.name != "nt":
        path.chmod(0o644)


def stage_overlay(repo, target_root, tag, *, include_luci_ota=True, clean=False, base_sysupgrade=None):
    """Stage repo-sourced AP3000M runtime files, rc.d links, build tag, and sysupgrade.conf."""
    repo = Path(repo)
    target_root = Path(target_root)
    profile = json.loads((repo / "Profiles/AP3000M.json").read_text(encoding="utf-8"))

    if clean and target_root.exists():
        for child in target_root.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
    target_root.mkdir(parents=True, exist_ok=True)

    staged = []
    for item in profile["required_files"]:
        source_rel = item.get("source")
        if not source_rel:
            continue
        if not include_luci_ota and source_rel.startswith(PACKAGE_OWNED_PREFIXES):
            continue
        src = repo / source_rel
        if not src.is_file():
            raise FileNotFoundError(f"Missing required AP3000M source file: {src}")
        dst = target_root / item["path"].lstrip("/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if os.name != "nt":
            dst.chmod(0o755 if item.get("executable") else 0o644)
        staged.append(item["path"])

    for rel_link, target in RC_SYMLINKS:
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

    write_sysupgrade_conf(target_root / "etc/sysupgrade.conf", base_text=base_sysupgrade)
    return staged


def stage_base_files(repo, tree, tag):
    """Install AP3000M files into package/base-files/files and package/luci-app-ap3000m-ota."""
    repo = Path(repo)
    tree = Path(tree)
    verify_ota_rendered(repo)
    bf = tree / "package/base-files/files"
    staged = stage_overlay(repo, bf, tag, include_luci_ota=False, clean=False)

    # Remove retired legacy paths if present in base-files tree.
    for retired in (
        "etc/init.d/ap3000m-rdnis-guard",
        "etc/rc.d/S98ap3000m-rdnis-guard",
        "etc/uci-defaults/99-ap3000m-rdnis-cron",
        "etc/hotplug.d/net/20-ap3000m-net-tune",
    ):
        p = bf / retired
        if p.exists() or p.is_symlink():
            p.unlink()

    for pkg_name in ("luci-app-ap3000m-ota", "luci-app-ap3000m-dash", "luci-theme-zwrt"):
        pkg_src = repo / "Scripts/AP3000M" / pkg_name
        if not pkg_src.is_dir():
            raise FileNotFoundError(f"Missing required LuCI package: {pkg_src}")
        pkg_dst = tree / "package" / pkg_name
        if pkg_dst.exists():
            shutil.rmtree(pkg_dst)
        shutil.copytree(pkg_src, pkg_dst)
    return staged


def write_ota_update_assets(repo, upload_dir, tag, name="AP3000M"):
    """Verify and emit standalone OTA client + update metadata JSON into upload_dir."""
    if name != "AP3000M":
        raise ValueError(f"unsupported OTA model: {name}")
    repo = Path(repo)
    upload_dir = Path(upload_dir)
    verify_ota_rendered(repo)
    model = "ap3000m"
    source = repo / "Scripts" / name / "ota"
    abi = (source / "runtime-abi").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9]+", abi):
        raise ValueError(f"invalid OTA runtime ABI: {abi!r}")
    script = (source / f"{model}-ota").read_bytes()
    ota_dst = upload_dir / f"{model}-ota"
    ota_dst.write_bytes(script)
    metadata = {
        "schema": 1,
        "model": model,
        "runtime_abi": abi,
        "tag": tag,
        "asset": f"{model}-ota",
        "size": len(script),
        "sha256": hashlib.sha256(script).hexdigest(),
        "requires": ["curl", "jq", "sha256sum", "sysupgrade", "flock"],
    }
    meta_dst = upload_dir / f"{model}-ota-update.json"
    write_text(meta_dst, json.dumps(metadata, indent=2) + "\n")
    return ota_dst, meta_dst


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_bf = sub.add_parser("stage-base-files")
    p_bf.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    p_bf.add_argument("--tree", type=Path, default=Path.cwd())
    p_bf.add_argument("--tag", default=os.environ.get("WRT_RELEASE_TAG", ""))
    args = parser.parse_args()
    if args.cmd == "stage-base-files":
        if not args.tag.strip():
            raise SystemExit("missing release tag")
        staged = stage_base_files(args.repo.resolve(), args.tree.resolve(), args.tag.strip())
        print(f"==> [AP3000M] 已投放 {len(staged)} 个运行时文件、rc.d 软链、sysupgrade.conf 与 luci-app-ap3000m-ota（标签 {args.tag.strip()}）")


if __name__ == "__main__":
    main()
