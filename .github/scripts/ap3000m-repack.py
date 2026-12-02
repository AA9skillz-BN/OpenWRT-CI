#!/usr/bin/env python3
"""Stage AP3000M custom runtime overlay and package list for fast ImageBuilder repacking."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil

SYSUPGRADE_KEEP = (
    "/etc/ap3000m-pending",
    "/etc/ap3000m-result",
    "/etc/ap3000m-backups",
    "/opt/open-box",
    "/etc/init.d/openbox",
    "/etc/init.d/openbox-panel",
    "/etc/rc.d/S98openbox-panel",
    "/etc/rc.d/S99openbox",
    "/usr/share/luci/menu.d/luci-app-openbox.json",
    "/www/luci-static/resources/view/openbox",
)

RC_SYMLINKS = (
    ("etc/rc.d/S90ap3000m-fm350-usb-compat", "../init.d/ap3000m-fm350-usb-compat"),
    ("etc/rc.d/S94ap3000m-fm350-prepare", "../init.d/ap3000m-fm350-prepare"),
    ("etc/rc.d/S99ap3000m-ota-boot", "../init.d/ap3000m-ota-boot"),
)

# Pseudo-packages listed in manifests that ImageBuilder resolves internally.
MANIFEST_SKIP = {"kernel", "libc", "libgcc1", "libpthread", "librt"}

IMAGE_MK_OLD = "    _COMPILE_TARGET := $$(if $(CONFIG_IB)$$(_PROFILE_SET),compile,compile-disabled)\n"
IMAGE_MK_NEW = "    _COMPILE_TARGET := $$(if $$(_PROFILE_SET),compile,compile-disabled)\n"


def patch_single_device_imagebuilder(tree):
    """Restrict ImageBuilder kernel compilation to selected profiles only.

    Upstream include/image.mk compiles kernels for every device in the subtarget
    whenever CONFIG_IB=y, which fails in single-device builds when unrelated
    devices (e.g. keenetic_kn-1012) require unbuilt per-device bootloaders.
    """
    image_mk = Path(tree) / "include/image.mk"
    if not image_mk.is_file():
        raise FileNotFoundError(f"Missing OpenWrt image.mk: {image_mk}")
    text = image_mk.read_text(encoding="utf-8")
    if IMAGE_MK_NEW in text and IMAGE_MK_OLD not in text:
        return False
    count = text.count(IMAGE_MK_OLD)
    if count != 1:
        raise ValueError(f"Expected 1 _COMPILE_TARGET CONFIG_IB anchor in {image_mk}, found {count}")
    with image_mk.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace(IMAGE_MK_OLD, IMAGE_MK_NEW, 1))
    return True


def packages_from_manifest(manifest_path):
    packages = []
    seen = set()
    for raw in Path(manifest_path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name = line.split(" - ", 1)[0].split()[0]
        if not name or name in MANIFEST_SKIP or name in seen:
            continue
        seen.add(name)
        packages.append(name)
    return packages


def stage_overlay(repo, overlay, tag):
    profile = json.loads((repo / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
    if overlay.exists():
        shutil.rmtree(overlay)
    overlay.mkdir(parents=True, exist_ok=True)

    staged = []
    for item in profile["required_files"]:
        source_rel = item.get("source")
        if not source_rel:
            continue
        src = repo / source_rel
        if not src.is_file():
            raise FileNotFoundError(f"Missing required AP3000M source file: {src}")
        dst = overlay / item["path"].lstrip("/")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        if os.name != "nt":
            dst.chmod(0o755 if item.get("executable") else 0o644)
        staged.append(item["path"])

    for rel_link, target in RC_SYMLINKS:
        link_path = overlay / rel_link
        link_path.parent.mkdir(parents=True, exist_ok=True)
        if link_path.exists() or link_path.is_symlink():
            link_path.unlink()
        if os.name == "nt":
            link_path.write_text(target + "\n", encoding="utf-8", newline="\n")
        else:
            os.symlink(target, link_path)

    tag_file = overlay / profile["build_tag_file"].lstrip("/")
    tag_file.parent.mkdir(parents=True, exist_ok=True)
    tag_file.write_text(tag.strip() + "\n", encoding="utf-8", newline="\n")
    if os.name != "nt":
        tag_file.chmod(0o644)

    sysupgrade = overlay / "etc/sysupgrade.conf"
    sysupgrade.parent.mkdir(parents=True, exist_ok=True)
    lines = ["## AP3000M preserved paths across sysupgrade/OTA", *SYSUPGRADE_KEEP]
    sysupgrade.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    if os.name != "nt":
        sysupgrade.chmod(0o644)

    return staged


def write_ota_metadata(upload_dir, image_path, tag):
    data = image_path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    (upload_dir / "sha256sums").write_text(
        f"{sha256}  {image_path.name}\n", encoding="utf-8", newline="\n"
    )
    meta = {
        "schema": 1,
        "model": "AP3000M",
        "tag": tag,
        "image": image_path.name,
        "size": len(data),
        "sha256": sha256,
        "repack": True,
    }
    (upload_dir / "AP3000M-ota-update.json").write_text(
        json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--repo", type=Path, default=Path.cwd())
    p_stage.add_argument("--overlay", type=Path, required=True)
    p_stage.add_argument("--tag", required=True)
    p_stage.add_argument("--manifest", type=Path, required=True)
    p_stage.add_argument("--packages-out", type=Path, required=True)

    p_meta = sub.add_parser("metadata")
    p_meta.add_argument("--upload-dir", type=Path, required=True)
    p_meta.add_argument("--image", type=Path, required=True)
    p_meta.add_argument("--tag", required=True)

    p_ib = sub.add_parser("patch-ib")
    p_ib.add_argument("--tree", type=Path, default=Path.cwd())

    args = parser.parse_args()
    if args.cmd == "stage":
        staged = stage_overlay(args.repo, args.overlay, args.tag)
        pkgs = packages_from_manifest(args.manifest)
        args.packages_out.write_text(" ".join(pkgs) + "\n", encoding="utf-8", newline="\n")
        print(f"Staged {len(staged)} AP3000M runtime files and {len(pkgs)} packages from manifest.")
    elif args.cmd == "metadata":
        digest = write_ota_metadata(args.upload_dir, args.image, args.tag)
        print(f"Generated OTA metadata for {args.image.name} (sha256={digest[:16]}...)")
    elif args.cmd == "patch-ib":
        changed = patch_single_device_imagebuilder(args.tree)
        state = "patched" if changed else "already patched"
        print(f"include/image.mk single-device ImageBuilder compile guard: {state}.")


if __name__ == "__main__":
    main()
