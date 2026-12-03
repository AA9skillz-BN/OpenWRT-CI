#!/usr/bin/env python3
"""Stage AP3000M custom runtime overlay, patch single-device ImageBuilder, and verify repacked images."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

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

IMAGE_MK_PATCHES = (
    (
        "_COMPILE_TARGET",
        "    _COMPILE_TARGET := $$(if $(CONFIG_IB)$$(_PROFILE_SET),compile,compile-disabled)\n",
        "    _COMPILE_TARGET := $$(if $$(_PROFILE_SET),compile,compile-disabled)\n",
    ),
    (
        "install-kernel-image",
        "    ifdef CONFIG_IB\n      install: $$(KDIR_KERNEL_IMAGE)\n    endif\n",
        "    ifdef CONFIG_IB\n      install: $$(if $$(_PROFILE_SET),$$(KDIR_KERNEL_IMAGE))\n    endif\n",
    ),
    (
        "Device/BuildSelected",
        "  ifneq ($(CONFIG_IB)$$(_PROFILE_SET),)\n",
        "  ifneq ($$(_PROFILE_SET),)\n",
    ),
)

AP3000M_DEVICE_BLOCK = re.compile(r"(define Device/airpi_ap3000m\n.*?^endef\n)", re.MULTILINE | re.DOTALL)
AP3000M_DEFAULT_N = "  DEFAULT := n\n"


def patch_single_device_imagebuilder(tree):
    """Patch OpenWrt build rules so CONFIG_IB=y builds only airpi_ap3000m and exposes it in ImageBuilder.

    1. include/image.mk normally forces every device in the subtarget to build
       kernels/compile artifacts whenever CONFIG_IB=y, which fails in single-device
       builds when unrelated devices (e.g. keenetic_kn-1012) require unbuilt bootloaders.
    2. target/linux/mediatek/image/filogic.mk marks Device/airpi_ap3000m with
       DEFAULT := n, which causes ImageBuilder's target-metadata.pl and IB=1 rules
       to reject/skip PROFILE=airpi_ap3000m during fast repacks.
    """
    tree = Path(tree)
    changed = False

    image_mk = tree / "include/image.mk"
    if not image_mk.is_file():
        raise FileNotFoundError(f"Missing OpenWrt image.mk: {image_mk}")
    text = image_mk.read_text(encoding="utf-8")
    updated = text
    for label, old, new in IMAGE_MK_PATCHES:
        if new in updated and old not in updated:
            continue
        count = updated.count(old)
        if count != 1:
            raise ValueError(f"Expected 1 {label} CONFIG_IB anchor in {image_mk}, found {count}")
        updated = updated.replace(old, new, 1)
    if updated != text:
        with image_mk.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(updated)
        changed = True

    filogic_mk = tree / "target/linux/mediatek/image/filogic.mk"
    if not filogic_mk.is_file():
        raise FileNotFoundError(f"Missing mediatek filogic.mk: {filogic_mk}")
    filogic_text = filogic_mk.read_text(encoding="utf-8")
    blocks = AP3000M_DEVICE_BLOCK.findall(filogic_text)
    if len(blocks) != 1:
        raise ValueError(f"Expected 1 Device/airpi_ap3000m block in {filogic_mk}, found {len(blocks)}")
    block = blocks[0]
    if AP3000M_DEFAULT_N in block:
        if block.count(AP3000M_DEFAULT_N) != 1:
            raise ValueError(f"Unexpected DEFAULT := n count in Device/airpi_ap3000m ({filogic_mk})")
        new_block = block.replace(AP3000M_DEFAULT_N, "", 1)
        with filogic_mk.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(filogic_text.replace(block, new_block, 1))
        changed = True

    # Ensure make defconfig regenerates tmp/.targetinfo without DEFAULT := n.
    targetinfo = tree / "tmp/.targetinfo"
    if targetinfo.exists():
        targetinfo.unlink()

    return changed


def default_packages_from_ib_info(info_text, profile_name="airpi_ap3000m"):
    """Extract Default Packages and the profile's default Packages from `make info` output."""
    defaults = []
    seen = set()
    in_profile = False
    for raw in info_text.splitlines():
        line = raw.rstrip()
        if line.startswith("Default Packages:"):
            for pkg in line.split(":", 1)[1].split():
                if pkg and not pkg.startswith("-") and pkg not in seen:
                    seen.add(pkg)
                    defaults.append(pkg)
            continue
        if line == f"{profile_name}:":
            in_profile = True
            continue
        if in_profile:
            if line and not line[0].isspace():
                in_profile = False
            elif line.strip().startswith("Packages:"):
                for pkg in line.split(":", 1)[1].split():
                    if pkg and not pkg.startswith("-") and pkg not in seen:
                        seen.add(pkg)
                        defaults.append(pkg)
    return defaults


def packages_from_manifest(manifest_path, ib_defaults=None):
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

    # Explicitly drop default/profile packages that were replaced or disabled in the
    # baseline build (e.g. dnsmasq when dnsmasq-full is installed), so standalone
    # ImageBuilder never fails on missing or conflicting default packages.
    exclusions = []
    excluded_seen = set()
    if "dnsmasq-full" in seen:
        for replaced in ("dnsmasq", "dnsmasq-dhcpv6"):
            if replaced not in seen and replaced not in excluded_seen:
                excluded_seen.add(replaced)
                exclusions.append(f"-{replaced}")
    for pkg in ib_defaults or ():
        if pkg not in seen and pkg not in MANIFEST_SKIP and pkg not in excluded_seen:
            excluded_seen.add(pkg)
            exclusions.append(f"-{pkg}")
    return [*exclusions, *packages]


def stage_overlay(repo, overlay, tag):
    profile = json.loads((repo / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
    if overlay.exists():
        for child in overlay.iterdir():
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()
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
            with link_path.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(target + "\n")
        else:
            os.symlink(target, link_path)

    tag_file = overlay / profile["build_tag_file"].lstrip("/")
    tag_file.parent.mkdir(parents=True, exist_ok=True)
    with tag_file.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(tag.strip() + "\n")
    if os.name != "nt":
        tag_file.chmod(0o644)

    sysupgrade = overlay / "etc/sysupgrade.conf"
    sysupgrade.parent.mkdir(parents=True, exist_ok=True)
    lines = ["## AP3000M preserved paths across sysupgrade/OTA", *SYSUPGRADE_KEEP]
    with sysupgrade.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    if os.name != "nt":
        sysupgrade.chmod(0o644)

    return staged


def write_ota_metadata(upload_dir, image_path, tag, repo=None):
    data = image_path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()
    files = [image_path]
    if repo is not None:
        ota_dir = Path(repo) / "Scripts/AP3000M/ota"
        abi = (ota_dir / "runtime-abi").read_text(encoding="utf-8").strip()
        script_bytes = (ota_dir / "ap3000m-ota").read_bytes()
        ota_dst = upload_dir / "ap3000m-ota"
        ota_dst.write_bytes(script_bytes)
        ota_meta = {
            "schema": 1,
            "model": "ap3000m",
            "runtime_abi": abi,
            "tag": tag,
            "asset": "ap3000m-ota",
            "size": len(script_bytes),
            "sha256": hashlib.sha256(script_bytes).hexdigest(),
            "requires": ["curl", "jq", "sha256sum", "sysupgrade", "flock"],
        }
        ota_meta_dst = upload_dir / "ap3000m-ota-update.json"
        with ota_meta_dst.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(ota_meta, indent=2) + "\n")
        files.extend([ota_dst, ota_meta_dst])
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(files, key=lambda p: p.name)]
    with (upload_dir / "sha256sums").open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return sha256


def verify_repacked_image(repo, image_path, tag):
    """Run device_image payload verification on a repacked sysupgrade tar image."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import device_image

    profile = json.loads((Path(repo) / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
    # ImageBuilder does not carry the full OpenWrt source tree; verify every repo-sourced
    # overlay file byte-for-byte, plus existence/executable/ELF/LuCI-menu checks for the rest.
    repack_profile = dict(profile)
    repack_profile["required_files"] = [
        {k: v for k, v in item.items() if k not in ("build_source", "luci_view_build_root")}
        for item in profile["required_files"]
    ]
    with tarfile.open(image_path, "r") as archive:
        members = [m for m in archive.getmembers() if m.isfile()]
        kernels = [m for m in members if m.name.endswith("/kernel") and m.size > 0]
        roots = [m for m in members if m.name.endswith("/root") and m.size > 0]
        if len(kernels) != 1 or len(roots) != 1:
            raise ValueError(
                f"Expected single nonempty kernel and root in {image_path}, "
                f"found {len(kernels)} kernel / {len(roots)} root"
            )
        if kernels[0].name.rsplit("/", 1)[0] != roots[0].name.rsplit("/", 1)[0]:
            raise ValueError("kernel/root belong to different sysupgrade directories")
        prev_tag = os.environ.get("WRT_RELEASE_TAG")
        os.environ["WRT_RELEASE_TAG"] = tag
        try:
            with tempfile.TemporaryDirectory(prefix="repack-verify-") as tmp:
                reports = Path(tmp)
                device_image.verify_payload(archive, kernels[0], roots[0], repack_profile, Path(repo), reports)
                return json.loads((reports / "verified-payload.json").read_text(encoding="utf-8"))
        finally:
            if prev_tag is None:
                os.environ.pop("WRT_RELEASE_TAG", None)
            else:
                os.environ["WRT_RELEASE_TAG"] = prev_tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--repo", type=Path, default=Path.cwd())
    p_stage.add_argument("--overlay", type=Path, required=True)
    p_stage.add_argument("--tag", required=True)
    p_stage.add_argument("--manifest", type=Path, required=True)
    p_stage.add_argument("--packages-out", type=Path, required=True)
    p_stage.add_argument("--ib-dir", type=Path, default=None)

    p_meta = sub.add_parser("metadata")
    p_meta.add_argument("--repo", type=Path, default=Path.cwd())
    p_meta.add_argument("--upload-dir", type=Path, required=True)
    p_meta.add_argument("--image", type=Path, required=True)
    p_meta.add_argument("--tag", required=True)

    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--repo", type=Path, default=Path.cwd())
    p_verify.add_argument("--image", type=Path, required=True)
    p_verify.add_argument("--tag", required=True)

    p_ib = sub.add_parser("patch-ib")
    p_ib.add_argument("--tree", type=Path, default=Path.cwd())

    args = parser.parse_args()
    if args.cmd == "stage":
        ib_defaults = None
        if args.ib_dir is not None:
            info = subprocess.check_output(
                ["make", "--no-print-directory", "-C", str(args.ib_dir), "info"],
                text=True,
                encoding="utf-8",
            )
            ib_defaults = default_packages_from_ib_info(info, "airpi_ap3000m")
        staged = stage_overlay(args.repo, args.overlay, args.tag)
        pkgs = packages_from_manifest(args.manifest, ib_defaults=ib_defaults)
        with args.packages_out.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(" ".join(pkgs) + "\n")
        print(f"Staged {len(staged)} AP3000M runtime files and {len(pkgs)} package specs from manifest.")
    elif args.cmd == "metadata":
        digest = write_ota_metadata(args.upload_dir, args.image, args.tag, repo=args.repo)
        print(f"Generated OTA metadata and sha256sums for {args.image.name} (sha256={digest[:16]}...)")
    elif args.cmd == "verify":
        evidence = verify_repacked_image(args.repo, args.image, args.tag)
        print(f"Verified repacked image DTB {evidence['dtb_compatible']} and {len(evidence['verified_files'])} files.")
    elif args.cmd == "patch-ib":
        changed = patch_single_device_imagebuilder(args.tree)
        state = "patched" if changed else "already patched"
        print(f"Single-device ImageBuilder rules (include/image.mk + filogic.mk): {state}.")


if __name__ == "__main__":
    main()
