#!/usr/bin/env python3
"""Stage AP3000M runtime overlay, select verified base ImageBuilder, patch IB rules, and verify repacked images."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from actions_evidence import (
    DEVICE_WORKFLOWS,
    artifact_for_run,
    device_run,
    download_zip,
    number,
    require,
    require_steps,
)
import ap3000m_assets

SYSUPGRADE_KEEP = ap3000m_assets.SYSUPGRADE_KEEP
RC_SYMLINKS = ap3000m_assets.RC_SYMLINKS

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
    """Patch OpenWrt build rules so CONFIG_IB=y builds only airpi_ap3000m and exposes it in ImageBuilder."""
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
        ap3000m_assets.write_text(image_mk, updated)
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
        ap3000m_assets.write_text(filogic_mk, filogic_text.replace(block, new_block, 1))
        changed = True

    targetinfo = tree / "tmp/.targetinfo"
    if targetinfo.exists():
        targetinfo.unlink()

    return changed


def default_packages_from_ib_info(info_text):
    """Extract Default Packages from `make info` output."""
    defaults = []
    seen = set()
    for raw in info_text.splitlines():
        line = raw.rstrip()
        if line.startswith("Default Packages:"):
            for pkg in line.split(":", 1)[1].split():
                if pkg and not pkg.startswith("-") and pkg not in seen:
                    seen.add(pkg)
                    defaults.append(pkg)
            break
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


ZWRT_BUILD_PREFIX = "package/luci-theme-zwrt/"
ZWRT_OTA_BUILD_PREFIX = "package/luci-app-zwrt-ota/"
ZWRT_FAN_BUILD_PREFIX = "package/luci-app-zwrt-fancontrol/luci-app-zwrt-fancontrol/"
ZWRT_TURBOACC_BUILD_PREFIX = "package/luci-app-zwrt-turboacc/"
EXTERNAL_BUILD_PREFIXES = (
    ZWRT_BUILD_PREFIX,
    ZWRT_OTA_BUILD_PREFIX,
    ZWRT_FAN_BUILD_PREFIX,
    ZWRT_TURBOACC_BUILD_PREFIX,
)


def _load_device_build():
    script = Path(__file__).resolve().with_name("device-build.py")
    spec = importlib.util.spec_from_file_location("_repack_device_build", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stage_external_plugin(repo, overlay, lock_key, build_prefix, mode="auto", *, validator=None):
    """Fetch and overlay pure-data external plugin files from Profiles/packages.lock.json."""
    if mode not in ("base", "locked", "latest", "auto"):
        raise ValueError(f"unsupported {lock_key} mode: {mode}")
    if mode == "base":
        return {"mode": "base", "requested_mode": "base", "commit": None, "fallback": False, "files": []}

    repo = Path(repo)
    overlay = Path(overlay)
    locks = json.loads((repo / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    if lock_key not in locks:
        raise ValueError(f"Profiles/packages.lock.json missing '{lock_key}' plugin lock")
    lock = locks[lock_key]
    db = _load_device_build()
    validate = validator or db.default_plugin_validator
    resolve_mode = "latest" if mode in ("latest", "auto") else "locked"
    resolved, meta = db.resolve_plugin(lock_key, lock, resolve_mode)
    effective_mode = resolve_mode
    effective_commit = resolved["commit"]
    fallback = False

    with tempfile.TemporaryDirectory(prefix=f"repack-{lock_key}-") as tmp:
        tree = Path(tmp)
        (tree / "feeds").mkdir()
        db.fetch_plugin_revision(lock_key, resolved, tree, effective_commit, skip_replace=True)
        try:
            validate(repo, "AP3000M", lock_key, tree)
        except db.PluginIncompatible:
            if mode != "auto":
                raise
            effective_commit = lock["commit"]
            effective_mode = "locked"
            fallback = True
            db.fetch_plugin_revision(lock_key, lock, tree, effective_commit, skip_replace=True)
            validate(repo, "AP3000M", lock_key, tree)

        profile = json.loads((repo / "Profiles/AP3000M.json").read_text(encoding="utf-8"))
        staged = []
        for item in profile["required_files"]:
            bs = item.get("build_source", "")
            if not bs.startswith(build_prefix):
                continue
            src = tree / bs
            if not src.is_file():
                raise FileNotFoundError(f"Missing {lock_key} build_source file: {bs}")
            dst = overlay / item["path"].lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            if os.name != "nt":
                dst.chmod(0o755 if item.get("executable") else 0o644)
            staged.append(item["path"])
        if lock_key == "zwrt":
            (overlay / "www/luci-static/zwrt/wallpapers").mkdir(parents=True, exist_ok=True)
        elif lock_key == "zwrt-ota":
            compat_link = overlay / "usr/sbin/ap3000m-ota"
            compat_link.parent.mkdir(parents=True, exist_ok=True)
            if compat_link.exists() or compat_link.is_symlink():
                compat_link.unlink()
            if os.name == "nt":
                ap3000m_assets.write_text(compat_link, "zwrt-ota\n")
            else:
                os.symlink("zwrt-ota", compat_link)

    return {
        "mode": effective_mode,
        "requested_mode": mode,
        "url": lock["url"],
        "branch": meta.get("branch"),
        "commit": effective_commit,
        "locked_commit": lock["commit"],
        "fallback": fallback,
        "files": staged,
    }


def stage_external_zwrt_theme(repo, overlay, mode="auto", *, validator=None):
    """Fetch and overlay pure-data luci-theme-zwrt files from Profiles/packages.lock.json."""
    return stage_external_plugin(repo, overlay, "zwrt", ZWRT_BUILD_PREFIX, mode=mode, validator=validator)


def stage_external_zwrt_ota(repo, overlay, mode="auto", *, validator=None):
    """Fetch and overlay pure-data luci-app-zwrt-ota files from Profiles/packages.lock.json."""
    return stage_external_plugin(repo, overlay, "zwrt-ota", ZWRT_OTA_BUILD_PREFIX, mode=mode, validator=validator)


def stage_external_zwrt_fancontrol(repo, overlay, mode="auto", *, validator=None):
    """Fetch and overlay pure-data luci-app-zwrt-fancontrol files from Profiles/packages.lock.json."""
    return stage_external_plugin(repo, overlay, "zwrt-fancontrol", ZWRT_FAN_BUILD_PREFIX, mode=mode, validator=validator)


def stage_external_zwrt_turboacc(repo, overlay, mode="auto", *, validator=None):
    """Fetch and overlay pure-data luci-app-zwrt-turboacc files from Profiles/packages.lock.json."""
    return stage_external_plugin(repo, overlay, "zwrt-turboacc", ZWRT_TURBOACC_BUILD_PREFIX, mode=mode, validator=validator)


def stage_overlay(repo, overlay, tag, *, ib_dir=None):
    base_sysupgrade = ap3000m_assets.extract_base_files_sysupgrade(ib_dir)
    return ap3000m_assets.stage_overlay(
        repo,
        overlay,
        tag,
        include_luci_ota=True,
        clean=True,
        base_sysupgrade=base_sysupgrade,
    )


def _safe_extract_zip(archive_path, dest_dir):
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as bundle:
        for info in bundle.infolist():
            if info.is_dir():
                continue
            rel = Path(info.filename)
            require(not rel.is_absolute() and ".." not in rel.parts, f"Unsafe archive path: {info.filename}")
            require(not stat.S_ISLNK(info.external_attr >> 16), f"Unexpected archive symlink: {info.filename}")
            target = dest_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def _derive_source_label(source_lock_path):
    if source_lock_path is not None and source_lock_path.is_file():
        data = json.loads(source_lock_path.read_text(encoding="utf-8"))
        ap = data.get("AP3000M") if isinstance(data, dict) else None
        if isinstance(ap, dict) and ap.get("url") and ap.get("branch"):
            slug = ap["url"].removeprefix("https://github.com/").removesuffix(".git")
            owner = re.sub(r"[^A-Za-z0-9._-]", "-", slug.split("/", 1)[0])
            branch = re.sub(r"[^A-Za-z0-9._-]", "-", ap["branch"].replace("/", "-"))
            return owner, branch
    return "immortalwrt", "master"


def select_base_run(repo_slug, base_run_id, out_dir, *, branch="main"):
    """Verify baseline green AP3000M run via actions_evidence and extract its winning ImageBuilder."""
    run = device_run(repo_slug, base_run_id, branch)
    require(run["path"] == DEVICE_WORKFLOWS["AP3000M"], "BASE_RUN_ID must come from AP3000M.yml")
    require(run.get("conclusion") == "success", f"Base run {base_run_id} did not succeed ({run.get('conclusion')})")
    attempt = int(run["run_attempt"])
    artifact, selected = artifact_for_run(repo_slug, run, "AP3000M", "imagebuilder", only_attempt=attempt)
    require(selected == attempt, "Selected ImageBuilder artifact does not match the winning attempt")
    require_steps(
        repo_slug,
        base_run_id,
        attempt,
        {"Compile Firmware", "Verify and Package Device Firmware", "Upload ImageBuilder Artifact"},
    )
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    archive_zip = out_dir / "imagebuilder-artifact.zip"
    download_zip(repo_slug, artifact, archive_zip)
    raw_dir = out_dir / "artifact"
    _safe_extract_zip(archive_zip, raw_dir)

    ib_tars = sorted(raw_dir.rglob("*imagebuilder*.tar.*"))
    require(len(ib_tars) == 1, f"Expected 1 ImageBuilder archive in run {base_run_id}, found {len(ib_tars)}")
    manifests = sorted(raw_dir.rglob("*airpi_ap3000m*.manifest")) or sorted(raw_dir.rglob("*.manifest"))
    require(len(manifests) >= 1, f"Manifest not found in ImageBuilder artifact for run {base_run_id}")
    source_locks = sorted(raw_dir.rglob("source-lock.json"))
    source_info, source_branch = _derive_source_label(source_locks[0] if source_locks else None)

    extracted = out_dir / "extracted"
    if extracted.exists():
        shutil.rmtree(extracted)
    extracted.mkdir(parents=True)
    subprocess.run(["tar", "-xf", str(ib_tars[0]), "-C", str(extracted), "--strip-components=1"], check=True)
    return {
        "ib_dir": extracted,
        "manifest": manifests[0],
        "source_info": source_info,
        "source_branch": source_branch,
        "base_run_id": number(base_run_id),
        "base_attempt": attempt,
        "base_sha": run["head_sha"],
    }


def write_ota_metadata(
    upload_dir,
    image_path,
    tag,
    repo=None,
    *,
    manifest_path=None,
    config_path=None,
    ci_commit=None,
    notes_path=None,
    base_run_id=None,
    base_attempt=None,
    source_info=None,
    source_branch=None,
    ref_name=None,
    zwrt_theme_info=None,
    zwrt_ota_info=None,
    zwrt_fan_info=None,
    zwrt_turboacc_info=None,
    ota_source=None,
):
    upload_dir = Path(upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    image_path = Path(image_path)
    data = image_path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()

    if repo is not None and ota_source is not None:
        ap3000m_assets.write_ota_update_assets(repo, upload_dir, tag, name="AP3000M", ota_source=ota_source)
    if manifest_path is not None and Path(manifest_path).is_file():
        shutil.copy2(manifest_path, upload_dir / Path(manifest_path).name)
    if config_path is not None and Path(config_path).is_file():
        shutil.copy2(config_path, upload_dir / f"Config-{tag}.txt")
    if ci_commit:
        ap3000m_assets.write_text(upload_dir / "ci-commit.txt", ci_commit.strip() + "\n")

    files = [p for p in sorted(upload_dir.iterdir(), key=lambda p: p.name) if p.is_file() and p.name != "sha256sums"]
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in files]
    ap3000m_assets.write_text(upload_dir / "sha256sums", "\n".join(lines) + "\n")

    if notes_path is not None:
        branch_desc = f"`{ref_name}`" if ref_name else "当前分支"
        base_desc = f"Run `{base_run_id}` (attempt `{base_attempt}`)" if base_attempt else f"Run `{base_run_id}`"
        src_desc = f"`{source_info}/{source_branch}`" if (source_info and source_branch) else "基线源码"
        extra_lines = []
        if isinstance(zwrt_theme_info, dict) and zwrt_theme_info.get("commit"):
            fb = "（预检回退锁版本）" if zwrt_theme_info.get("fallback") else ""
            extra_lines.append(
                f"- 同步 ZWRT 主题：`AA9skillz-BN/luci-theme-zwrt` @ `{zwrt_theme_info['commit'][:12]}`"
                f"（`{zwrt_theme_info.get('mode', 'locked')}`{fb}，叠加 {len(zwrt_theme_info.get('files', []))} 个文件）"
            )
        if isinstance(zwrt_ota_info, dict) and zwrt_ota_info.get("commit"):
            fb = "（预检回退锁版本）" if zwrt_ota_info.get("fallback") else ""
            extra_lines.append(
                f"- 同步 ZWRT OTA：`AA9skillz-BN/luci-app-zwrt-ota` @ `{zwrt_ota_info['commit'][:12]}`"
                f"（`{zwrt_ota_info.get('mode', 'locked')}`{fb}，叠加 {len(zwrt_ota_info.get('files', []))} 个文件）"
            )
        if isinstance(zwrt_fan_info, dict) and zwrt_fan_info.get("commit"):
            fb = "（预检回退锁版本）" if zwrt_fan_info.get("fallback") else ""
            extra_lines.append(
                f"- 同步 ZWRT 风扇温控：`AA9skillz-BN/luci-app-zwrt-fancontrol` @ `{zwrt_fan_info['commit'][:12]}`"
                f"（`{zwrt_fan_info.get('mode', 'locked')}`{fb}，叠加 {len(zwrt_fan_info.get('files', []))} 个文件）"
            )
        if isinstance(zwrt_turboacc_info, dict) and zwrt_turboacc_info.get("commit"):
            fb = "（预检回退锁版本）" if zwrt_turboacc_info.get("fallback") else ""
            extra_lines.append(
                f"- 同步 ZWRT TurboACC：`AA9skillz-BN/luci-app-zwrt-turboacc` @ `{zwrt_turboacc_info['commit'][:12]}`"
                f"（`{zwrt_turboacc_info.get('mode', 'locked')}`{fb}，叠加 {len(zwrt_turboacc_info.get('files', []))} 个文件）"
            )
        zwrt_block = ("\n".join(extra_lines) + "\n\n") if extra_lines else ""
        notes = (
            "<!-- firmware-model: ap3000m -->\n"
            "**ZWRT · AirPi AP3000M 单机型固件（ImageBuilder 快速重打包）**\n\n"
            "设备：`airpi,ap3000m`\n\n"
            f"基于已验证基线编译 {base_desc}（{src_desc}）的 ImageBuilder，叠加 {branch_desc}"
            f"（提交 `{(ci_commit or '')[:12]}`）的 `Profiles/AP3000M.json` 运行时叠加文件。\n\n"
            f"{zwrt_block}"
            "注：快速重打包更新仓库 `source` 运行时脚本/仪表盘与外置纯前端/脚本插件（`luci-theme-zwrt` / `luci-app-zwrt-ota` / `luci-app-zwrt-fancontrol` / `luci-app-zwrt-turboacc`），不重编内核或 C/Rust 二进制。\n"
        )
        ap3000m_assets.write_text(notes_path, notes)

    return sha256


def verify_repacked_image(repo, image_path, tag, *, manifest_path=None, fwtool_path=None, overlay_dir=None):
    """Run required_packages, fwtool metadata, and device_image payload checks."""
    import device_image

    repo = Path(repo)
    overlay_root = Path(overlay_dir) if overlay_dir is not None else None
    profile = json.loads((repo / "Profiles/AP3000M.json").read_text(encoding="utf-8"))

    if manifest_path is not None:
        installed = {
            line.split()[0]
            for line in Path(manifest_path).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        missing = set(profile["required_packages"]) - installed
        if missing:
            raise ValueError("repacked manifest missing required_packages: " + ", ".join(sorted(missing)))

    if fwtool_path is not None:
        fwtool = Path(fwtool_path)
        if not fwtool.is_file():
            raise FileNotFoundError(f"Missing ImageBuilder fwtool: {fwtool}")
        with tempfile.TemporaryDirectory(prefix="repack-fwtool-") as tmp:
            meta_file = Path(tmp) / "image-metadata.json"
            subprocess.run([str(fwtool), "-i", str(meta_file), str(image_path)], check=True)
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        supported = meta.get("new_supported_devices", meta.get("supported_devices", []))
        if profile["supported_device"] not in supported:
            raise ValueError(f"wrong supported_devices in repacked image: {supported}")
        if meta.get("version", {}).get("target") != "mediatek/filogic":
            raise ValueError(f"repacked image metadata has wrong target: {meta.get('version')}")

    repack_profile = dict(profile)
    repack_items = []
    for item in profile["required_files"]:
        cleaned = {k: v for k, v in item.items() if k not in ("build_source", "luci_view_build_root")}
        bs = item.get("build_source", "")
        if overlay_root is not None and bs.startswith(EXTERNAL_BUILD_PREFIXES):
            rel = item["path"].lstrip("/")
            if (overlay_root / rel).is_file():
                cleaned["build_source"] = rel
        repack_items.append(cleaned)
    repack_profile["required_files"] = repack_items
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
                device_image.verify_payload(
                    archive, kernels[0], roots[0], repack_profile, repo, reports, tree=overlay_root
                )
                return json.loads((reports / "verified-payload.json").read_text(encoding="utf-8"))
        finally:
            if prev_tag is None:
                os.environ.pop("WRT_RELEASE_TAG", None)
            else:
                os.environ["WRT_RELEASE_TAG"] = prev_tag


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sel = sub.add_parser("select-base")
    p_sel.add_argument("--github-repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    p_sel.add_argument("--base-run-id", required=True)
    p_sel.add_argument("--out-dir", type=Path, required=True)
    p_sel.add_argument("--branch", default="main")
    p_sel.add_argument("--date", required=True)
    p_sel.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", "1"))
    p_sel.add_argument("--run-attempt", default=os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    p_sel.add_argument("--github-ref", default=os.environ.get("GITHUB_REF", "refs/heads/main"))

    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--repo", type=Path, default=Path.cwd())
    p_stage.add_argument("--overlay", type=Path, required=True)
    p_stage.add_argument("--tag", required=True)
    p_stage.add_argument("--manifest", type=Path, required=True)
    p_stage.add_argument("--packages-out", type=Path, required=True)
    p_stage.add_argument("--ib-dir", type=Path, default=None)
    p_stage.add_argument("--zwrt-theme-mode", choices=("base", "locked", "latest", "auto"), default="base")
    p_stage.add_argument("--zwrt-meta-out", type=Path, default=None)
    p_stage.add_argument("--zwrt-ota-mode", choices=("base", "locked", "latest", "auto"), default="base")
    p_stage.add_argument("--zwrt-ota-meta-out", type=Path, default=None)
    p_stage.add_argument("--zwrt-fan-mode", choices=("base", "locked", "latest", "auto"), default="base")
    p_stage.add_argument("--zwrt-fan-meta-out", type=Path, default=None)
    p_stage.add_argument("--zwrt-turboacc-mode", choices=("base", "locked", "latest", "auto"), default="base")
    p_stage.add_argument("--zwrt-turboacc-meta-out", type=Path, default=None)

    p_meta = sub.add_parser("metadata")
    p_meta.add_argument("--repo", type=Path, default=Path.cwd())
    p_meta.add_argument("--upload-dir", type=Path, required=True)
    p_meta.add_argument("--image", type=Path, required=True)
    p_meta.add_argument("--tag", required=True)
    p_meta.add_argument("--manifest", type=Path, default=None)
    p_meta.add_argument("--config", type=Path, default=None)
    p_meta.add_argument("--ci-commit", default=os.environ.get("GITHUB_SHA", ""))
    p_meta.add_argument("--notes-out", type=Path, default=None)
    p_meta.add_argument("--base-run-id", default="")
    p_meta.add_argument("--base-attempt", default="")
    p_meta.add_argument("--source-info", default="")
    p_meta.add_argument("--source-branch", default="")
    p_meta.add_argument("--ref-name", default=os.environ.get("GITHUB_REF_NAME", ""))
    p_meta.add_argument("--zwrt-meta", type=Path, default=None)
    p_meta.add_argument("--zwrt-ota-meta", type=Path, default=None)
    p_meta.add_argument("--zwrt-fan-meta", type=Path, default=None)
    p_meta.add_argument("--zwrt-turboacc-meta", type=Path, default=None)
    p_meta.add_argument("--ota-source", type=Path, default=None)

    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--repo", type=Path, default=Path.cwd())
    p_verify.add_argument("--image", type=Path, required=True)
    p_verify.add_argument("--tag", required=True)
    p_verify.add_argument("--manifest", type=Path, default=None)
    p_verify.add_argument("--fwtool", type=Path, default=None)
    p_verify.add_argument("--overlay-dir", type=Path, default=None)

    p_ib = sub.add_parser("patch-ib")
    p_ib.add_argument("--tree", type=Path, default=Path.cwd())

    args = parser.parse_args()
    if args.cmd == "select-base":
        info = select_base_run(args.github_repo, args.base_run_id, args.out_dir, branch=args.branch)
        tag = (
            f"AP3000M-{info['source_info']}-{info['source_branch']}-repack-"
            f"{args.date}-{number(args.run_id)}-{number(args.run_attempt)}"
        )
        if args.github_ref != "refs/heads/main":
            tag = "preview-" + tag
        if os.environ.get("GITHUB_ENV"):
            with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as fh:
                fh.write(f"IB_DIR={info['ib_dir']}\n")
                fh.write(f"MANIFEST_FILE={info['manifest']}\n")
                fh.write(f"REPACK_TAG={tag}\n")
                fh.write(f"SOURCE_INFO={info['source_info']}\n")
                fh.write(f"SOURCE_BRANCH={info['source_branch']}\n")
                fh.write(f"BASE_ATTEMPT={info['base_attempt']}\n")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(f"repack_tag={tag}\n")
        print(
            f"Verified base run {info['base_run_id']} attempt {info['base_attempt']} "
            f"({info['source_info']}/{info['source_branch']}); tag={tag}"
        )
    elif args.cmd == "stage":
        ib_defaults = None
        if args.ib_dir is not None:
            info = subprocess.check_output(
                ["make", "--no-print-directory", "-C", str(args.ib_dir), "info"],
                text=True,
                encoding="utf-8",
            )
            ib_defaults = default_packages_from_ib_info(info)
        staged = stage_overlay(args.repo, args.overlay, args.tag, ib_dir=args.ib_dir)
        zwrt_info = stage_external_zwrt_theme(args.repo, args.overlay, mode=args.zwrt_theme_mode)
        if args.zwrt_meta_out is not None:
            ap3000m_assets.write_text(args.zwrt_meta_out, json.dumps(zwrt_info, indent=2) + "\n")
        ota_info = stage_external_zwrt_ota(args.repo, args.overlay, mode=args.zwrt_ota_mode)
        if args.zwrt_ota_meta_out is not None:
            ap3000m_assets.write_text(args.zwrt_ota_meta_out, json.dumps(ota_info, indent=2) + "\n")
        fan_info = stage_external_zwrt_fancontrol(args.repo, args.overlay, mode=args.zwrt_fan_mode)
        if args.zwrt_fan_meta_out is not None:
            ap3000m_assets.write_text(args.zwrt_fan_meta_out, json.dumps(fan_info, indent=2) + "\n")
        ta_info = stage_external_zwrt_turboacc(args.repo, args.overlay, mode=args.zwrt_turboacc_mode)
        if args.zwrt_turboacc_meta_out is not None:
            ap3000m_assets.write_text(args.zwrt_turboacc_meta_out, json.dumps(ta_info, indent=2) + "\n")
        pkgs = packages_from_manifest(args.manifest, ib_defaults=ib_defaults)
        ap3000m_assets.write_text(args.packages_out, " ".join(pkgs) + "\n")
        notes_parts = []
        if zwrt_info.get("commit"):
            notes_parts.append(f"zwrt theme {zwrt_info['commit'][:12]} ({zwrt_info['mode']}, {len(zwrt_info['files'])} files)")
        if ota_info.get("commit"):
            notes_parts.append(f"zwrt ota {ota_info['commit'][:12]} ({ota_info['mode']}, {len(ota_info['files'])} files)")
        if fan_info.get("commit"):
            notes_parts.append(f"zwrt fan {fan_info['commit'][:12]} ({fan_info['mode']}, {len(fan_info['files'])} files)")
        if ta_info.get("commit"):
            notes_parts.append(f"zwrt turboacc {ta_info['commit'][:12]} ({ta_info['mode']}, {len(ta_info['files'])} files)")
        extra_note = (", " + ", ".join(notes_parts)) if notes_parts else ""
        print(f"Staged {len(staged)} AP3000M runtime files and {len(pkgs)} package specs from manifest{extra_note}.")
    elif args.cmd == "metadata":
        zwrt_info = None
        if args.zwrt_meta is not None and args.zwrt_meta.is_file():
            zwrt_info = json.loads(args.zwrt_meta.read_text(encoding="utf-8"))
        ota_info = None
        if args.zwrt_ota_meta is not None and args.zwrt_ota_meta.is_file():
            ota_info = json.loads(args.zwrt_ota_meta.read_text(encoding="utf-8"))
        fan_info = None
        if args.zwrt_fan_meta is not None and args.zwrt_fan_meta.is_file():
            fan_info = json.loads(args.zwrt_fan_meta.read_text(encoding="utf-8"))
        ta_info = None
        if args.zwrt_turboacc_meta is not None and args.zwrt_turboacc_meta.is_file():
            ta_info = json.loads(args.zwrt_turboacc_meta.read_text(encoding="utf-8"))
        digest = write_ota_metadata(
            args.upload_dir,
            args.image,
            args.tag,
            repo=args.repo,
            manifest_path=args.manifest,
            config_path=args.config,
            ci_commit=args.ci_commit or None,
            notes_path=args.notes_out,
            base_run_id=args.base_run_id or None,
            base_attempt=args.base_attempt or None,
            source_info=args.source_info or None,
            source_branch=args.source_branch or None,
            ref_name=args.ref_name or None,
            zwrt_theme_info=zwrt_info,
            zwrt_ota_info=ota_info,
            zwrt_fan_info=fan_info,
            zwrt_turboacc_info=ta_info,
            ota_source=args.ota_source,
        )
        print(f"Generated OTA metadata, provenance and sha256sums for {args.image.name} (sha256={digest[:16]}...)")
    elif args.cmd == "verify":
        evidence = verify_repacked_image(
            args.repo,
            args.image,
            args.tag,
            manifest_path=args.manifest,
            fwtool_path=args.fwtool,
            overlay_dir=args.overlay_dir,
        )
        print(f"Verified repacked image DTB {evidence['dtb_compatible']} and {len(evidence['verified_files'])} files.")
    elif args.cmd == "patch-ib":
        changed = patch_single_device_imagebuilder(args.tree)
        state = "patched" if changed else "already patched"
        print(f"Single-device ImageBuilder rules (include/image.mk + filogic.mk): {state}.")


if __name__ == "__main__":
    main()
