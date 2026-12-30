#!/usr/bin/env python3
"""Profile-driven fast ImageBuilder repack: base selection, overlay & declarative plugin sync, IB rules patch, and verification."""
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
    artifact_for_run,
    device_run,
    download_zip,
    get_device_workflows,
    number,
    require,
    require_steps,
)
import device_assets
import profile_registry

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

DEFAULT_N_LINE = "  DEFAULT := n\n"
VALID_PLUGIN_MODES = ("base", "locked", "latest", "auto")


def patch_single_device_imagebuilder(tree, *, image_device="airpi_ap3000m", ib_device_mk="target/linux/mediatek/image/filogic.mk"):
    """Patch OpenWrt build rules so CONFIG_IB=y builds only the selected device and exposes it in ImageBuilder."""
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
        device_assets.write_text(image_mk, updated)
        changed = True

    if ib_device_mk:
        device_mk = tree / ib_device_mk
        if not device_mk.is_file():
            raise FileNotFoundError(f"Missing target device image Makefile: {device_mk}")
        mk_text = device_mk.read_text(encoding="utf-8")
        pattern = re.compile(
            r"(define Device/" + re.escape(image_device) + r"\n.*?^endef\n)",
            re.MULTILINE | re.DOTALL,
        )
        blocks = pattern.findall(mk_text)
        if len(blocks) != 1:
            raise ValueError(f"Expected 1 Device/{image_device} block in {device_mk}, found {len(blocks)}")
        block = blocks[0]
        if DEFAULT_N_LINE in block:
            if block.count(DEFAULT_N_LINE) != 1:
                raise ValueError(f"Unexpected DEFAULT := n count in Device/{image_device} ({device_mk})")
            new_block = block.replace(DEFAULT_N_LINE, "", 1)
            device_assets.write_text(device_mk, mk_text.replace(block, new_block, 1))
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
    if "luci-app-zwrt-store" in seen:
        for replaced in ("luci-app-package-manager", "luci-app-opkg"):
            if replaced not in seen and replaced not in excluded_seen:
                excluded_seen.add(replaced)
                exclusions.append(f"-{replaced}")
    for pkg in ib_defaults or ():
        if pkg not in seen and pkg not in MANIFEST_SKIP and pkg not in excluded_seen:
            excluded_seen.add(pkg)
            exclusions.append(f"-{pkg}")
    return [*exclusions, *packages]


def parse_plugin_overrides(raw_spec, allowed_keys=None):
    """Parse optional 'key=mode,key2=mode2' per-plugin override string."""
    overrides = {}
    if not raw_spec or not raw_spec.strip():
        return overrides
    allowed = set(allowed_keys) if allowed_keys is not None else None
    for token in re.split(r"[\s,;]+", raw_spec.strip()):
        if not token:
            continue
        if "=" not in token:
            raise ValueError(f"Invalid plugin override (expected key=mode): {token!r}")
        key, mode = token.split("=", 1)
        key, mode = key.strip(), mode.strip()
        if allowed is not None and key not in allowed:
            raise ValueError(f"Unknown repack plugin override '{key}'; allowed: {sorted(allowed)}")
        if mode not in VALID_PLUGIN_MODES:
            raise ValueError(f"Unsupported mode '{mode}' for plugin '{key}'; expected one of {VALID_PLUGIN_MODES}")
        overrides[key] = mode
    return overrides


def _load_device_build():
    script = Path(__file__).resolve().with_name("device-build.py")
    spec = importlib.util.spec_from_file_location("_repack_device_build", script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def external_repack_prefixes(repo, device="AP3000M"):
    """Resolve build_source prefixes for all repack_plugins declared by a device profile."""
    repo = Path(repo)
    profile = profile_registry.load_profile(repo, device)
    locks = json.loads((repo / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    prefixes = []
    for key in profile_registry.repack_plugins(profile):
        entry = locks.get(key) or {}
        prefix = entry.get("repack_prefix")
        if not prefix and entry.get("directory"):
            prefix = f"package/{entry['directory']}/"
        if prefix:
            prefixes.append(prefix)
    return tuple(prefixes)


def stage_external_plugin(
    repo,
    overlay,
    lock_key,
    *,
    device="AP3000M",
    build_prefix=None,
    mode="auto",
    validator=None,
):
    """Fetch and overlay pure-data external plugin files declared in Profiles/packages.lock.json."""
    if mode not in VALID_PLUGIN_MODES:
        raise ValueError(f"unsupported {lock_key} mode: {mode}")
    if mode == "base":
        return {"key": lock_key, "mode": "base", "requested_mode": "base", "commit": None, "fallback": False, "files": [], "staged_entries": []}

    repo = Path(repo)
    overlay = Path(overlay)
    profile = profile_registry.load_profile(repo, device)
    locks = json.loads((repo / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    if lock_key not in locks:
        raise ValueError(f"Profiles/packages.lock.json missing '{lock_key}' plugin lock")
    lock = locks[lock_key]
    prefix = build_prefix or lock.get("repack_prefix") or f"package/{lock['directory']}/"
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
            validate(repo, device, lock_key, tree)
        except db.PluginIncompatible:
            if mode != "auto":
                raise
            effective_commit = lock["commit"]
            effective_mode = "locked"
            fallback = True
            db.fetch_plugin_revision(lock_key, lock, tree, effective_commit, skip_replace=True)
            validate(repo, device, lock_key, tree)

        staged = []
        staged_entries = []
        plugin_root_spec = next(
            (spec for spec in profile.get("required_plugin_roots") or () if spec.get("key") == lock_key),
            None,
        )
        if plugin_root_spec is not None:
            candidate_items = device_assets.expand_plugin_root_files(tree, plugin_root_spec)
        else:
            candidate_items = [
                item for item in profile["required_files"]
                if item.get("build_source", "").startswith(prefix)
            ]
        for item in candidate_items:
            bs = item.get("build_source", "")
            src = tree / bs
            if not src.is_file():
                raise FileNotFoundError(f"Missing {lock_key} build_source file: {bs}")
            dst = overlay / item["path"].lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            if os.name != "nt":
                dst.chmod(0o755 if item.get("executable") else 0o644)
            staged.append(item["path"])
            entry_meta = {"path": item["path"]}
            if item.get("executable"):
                entry_meta["executable"] = True
            if item.get("luci_view_entry"):
                entry_meta["luci_view_entry"] = item["luci_view_entry"]
            staged_entries.append(entry_meta)
        for extra_dir in lock.get("repack_dirs", ()):
            (overlay / extra_dir.lstrip("/")).mkdir(parents=True, exist_ok=True)
        if lock_key == "zwrt-ota":
            compat_rel = (profile.get("ota") or {}).get("compat_symlink")
            if compat_rel:
                compat_link = overlay / compat_rel.lstrip("/")
                compat_link.parent.mkdir(parents=True, exist_ok=True)
                if compat_link.exists() or compat_link.is_symlink():
                    compat_link.unlink()
                if os.name == "nt":
                    device_assets.write_text(compat_link, "zwrt-ota\n")
                else:
                    os.symlink("zwrt-ota", compat_link)

    return {
        "key": lock_key,
        "label": lock.get("label") or lock_key,
        "mode": effective_mode,
        "requested_mode": mode,
        "url": lock["url"],
        "branch": meta.get("branch"),
        "commit": effective_commit,
        "locked_commit": lock["commit"],
        "fallback": fallback,
        "files": staged,
        "staged_entries": staged_entries,
    }


def stage_all_external_plugins(repo, overlay, *, device="AP3000M", default_mode="auto", overrides=None, validator=None):
    """Declaratively stage every plugin listed in profile['repack_plugins']."""
    profile = profile_registry.load_profile(repo, device)
    keys = profile_registry.repack_plugins(profile)
    override_map = parse_plugin_overrides(overrides, allowed_keys=keys) if isinstance(overrides, str) else dict(overrides or {})
    results = {}
    for key in keys:
        mode = override_map.get(key, default_mode)
        results[key] = stage_external_plugin(repo, overlay, key, device=device, mode=mode, validator=validator)
    return results


def stage_overlay(repo, overlay, tag, *, device="AP3000M", ib_dir=None):
    base_sysupgrade = device_assets.extract_base_files_sysupgrade(ib_dir)
    return device_assets.stage_overlay(
        repo,
        overlay,
        tag,
        profile_name=device,
        include_inline_packages=True,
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


def _derive_source_label(source_lock_path, device="AP3000M"):
    if source_lock_path is not None and source_lock_path.is_file():
        data = json.loads(source_lock_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            entry = data.get(device) or next((v for v in data.values() if isinstance(v, dict)), None)
            if isinstance(entry, dict) and entry.get("url") and entry.get("branch"):
                slug = entry["url"].removeprefix("https://github.com/").removesuffix(".git")
                owner = re.sub(r"[^A-Za-z0-9._-]", "-", slug.split("/", 1)[0])
                branch = re.sub(r"[^A-Za-z0-9._-]", "-", entry["branch"].replace("/", "-"))
                return owner, branch
    return "immortalwrt", "master"


def select_base_run(repo_slug, base_run_id, out_dir, *, device="AP3000M", repo=None, branch="main"):
    """Verify baseline green device run via actions_evidence and extract its winning ImageBuilder."""
    workflows = get_device_workflows(repo)
    require(device in workflows, f"Unsupported device profile for repack: {device}")
    profile = profile_registry.load_profile(repo or profile_registry.DEFAULT_REPO, device)
    run = device_run(repo_slug, base_run_id, branch, workflows=workflows)
    require(run["path"] == workflows[device], f"BASE_RUN_ID must come from {workflows[device]}")
    require(run.get("conclusion") == "success", f"Base run {base_run_id} did not succeed ({run.get('conclusion')})")
    attempt = int(run["run_attempt"])
    artifact, selected = artifact_for_run(repo_slug, run, device, "imagebuilder", only_attempt=attempt)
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
    image_device = profile["image_device"]
    manifests = sorted(raw_dir.rglob(f"*{image_device}*.manifest")) or sorted(raw_dir.rglob("*.manifest"))
    require(len(manifests) >= 1, f"Manifest not found in ImageBuilder artifact for run {base_run_id}")
    source_locks = sorted(raw_dir.rglob("source-lock.json"))
    source_info, source_branch = _derive_source_label(source_locks[0] if source_locks else None, device=device)

    extracted = out_dir / "extracted"
    if extracted.exists():
        shutil.rmtree(extracted)
    extracted.mkdir(parents=True)
    subprocess.run(["tar", "-xf", str(ib_tars[0]), "-C", str(extracted), "--strip-components=1"], check=True)
    return {
        "device": device,
        "model_id": profile_registry.model_id(device, profile),
        "image_device": image_device,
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
    device="AP3000M",
    manifest_path=None,
    config_path=None,
    ci_commit=None,
    notes_path=None,
    base_run_id=None,
    base_attempt=None,
    source_info=None,
    source_branch=None,
    ref_name=None,
    plugins_info=None,
    ota_source=None,
):
    upload_dir = Path(upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    image_path = Path(image_path)
    data = image_path.read_bytes()
    sha256 = hashlib.sha256(data).hexdigest()

    profile = profile_registry.load_profile(repo or profile_registry.DEFAULT_REPO, device)
    model = profile_registry.model_id(device, profile)

    if repo is not None and ota_source is not None:
        device_assets.write_ota_update_assets(repo, upload_dir, tag, name=device, ota_source=ota_source)
    if manifest_path is not None and Path(manifest_path).is_file():
        shutil.copy2(manifest_path, upload_dir / Path(manifest_path).name)
    if config_path is not None and Path(config_path).is_file():
        shutil.copy2(config_path, upload_dir / f"Config-{tag}.txt")
    if ci_commit:
        device_assets.write_text(upload_dir / "ci-commit.txt", ci_commit.strip() + "\n")

    files = [p for p in sorted(upload_dir.iterdir(), key=lambda p: p.name) if p.is_file() and p.name != "sha256sums"]
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in files]
    device_assets.write_text(upload_dir / "sha256sums", "\n".join(lines) + "\n")

    if notes_path is not None:
        branch_desc = f"`{ref_name}`" if ref_name else "当前分支"
        base_desc = f"Run `{base_run_id}` (attempt `{base_attempt}`)" if base_attempt else f"Run `{base_run_id}`"
        src_desc = f"`{source_info}/{source_branch}`" if (source_info and source_branch) else "基线源码"
        extra_lines = []
        for key, info in (plugins_info or {}).items():
            if not isinstance(info, dict) or not info.get("commit"):
                continue
            slug = (info.get("url") or key).removeprefix("https://github.com/").removesuffix(".git")
            label = info.get("label") or key
            fb = "（预检回退锁版本）" if info.get("fallback") else ""
            extra_lines.append(
                f"- 同步 {label}：`{slug}` @ `{info['commit'][:12]}`"
                f"（`{info.get('mode', 'locked')}`{fb}，叠加 {len(info.get('files', []))} 个文件）"
            )
        zwrt_block = ("\n".join(extra_lines) + "\n\n") if extra_lines else ""
        plugin_list = " / ".join(f"`{k}`" for k in profile_registry.repack_plugins(profile)) or "外置纯数据插件"
        notes = (
            f"<!-- firmware-model: {model} -->\n"
            f"**ZWRT · {profile['title']} 单机型固件（ImageBuilder 快速重打包）**\n\n"
            f"设备：`{profile['supported_device']}`\n\n"
            f"基于已验证基线编译 {base_desc}（{src_desc}）的 ImageBuilder，叠加 {branch_desc}"
            f"（提交 `{(ci_commit or '')[:12]}`）的 `Profiles/{device}.json` 运行时叠加文件。\n\n"
            f"{zwrt_block}"
            f"注：快速重打包更新仓库 `source` 运行时脚本与外置纯前端/脚本插件（{plugin_list}），不重编内核或 C/Rust 二进制。\n"
        )
        device_assets.write_text(notes_path, notes)

    return sha256


def verify_repacked_image(repo, image_path, tag, *, device="AP3000M", manifest_path=None, fwtool_path=None, overlay_dir=None, plugins_meta=None):
    """Run required_packages, fwtool metadata, and device_image payload checks for any ZWRT profile."""
    import device_image

    repo = Path(repo)
    overlay_root = Path(overlay_dir) if overlay_dir is not None else None
    profile = profile_registry.load_profile(repo, device)
    target_name, subtarget_name = profile_registry.target_subtarget(profile)
    target_rel = f"{target_name}/{subtarget_name}"
    ext_prefixes = external_repack_prefixes(repo, device)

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
        if meta.get("version", {}).get("target") != target_rel:
            raise ValueError(f"repacked image metadata has wrong target: {meta.get('version')}")

    repack_profile = {k: v for k, v in profile.items() if k != "required_plugin_roots"}
    repack_items = []
    seen_paths = set()
    for item in profile["required_files"]:
        cleaned = {k: v for k, v in item.items() if k not in ("build_source", "luci_view_build_root")}
        bs = item.get("build_source", "")
        if overlay_root is not None and ext_prefixes and bs.startswith(ext_prefixes):
            rel = item["path"].lstrip("/")
            if (overlay_root / rel).is_file():
                cleaned["build_source"] = rel
        repack_items.append(cleaned)
        seen_paths.add(cleaned["path"])
    if isinstance(plugins_meta, dict):
        for entry in plugins_meta.values():
            if not isinstance(entry, dict) or not entry.get("commit"):
                continue
            for staged_item in entry.get("staged_entries") or ():
                path = staged_item["path"]
                if path in seen_paths:
                    continue
                rel = path.lstrip("/")
                item = {"path": path}
                if staged_item.get("executable"):
                    item["executable"] = True
                if overlay_root is not None and (overlay_root / rel).is_file():
                    item["build_source"] = rel
                if staged_item.get("luci_view_entry"):
                    item["luci_view_entry"] = staged_item["luci_view_entry"]
                    if overlay_root is not None:
                        item["luci_view_build_root"] = "www/luci-static/resources/view"
                repack_items.append(item)
                seen_paths.add(path)
    for spec in profile.get("required_plugin_roots") or ():
        menu_path = spec.get("menu_path")
        if menu_path and menu_path not in seen_paths:
            menu_item = {"path": menu_path}
            if spec.get("luci_view_entry"):
                menu_item["luci_view_entry"] = spec["luci_view_entry"]
            repack_items.append(menu_item)
            seen_paths.add(menu_path)
    repack_profile["required_files"] = repack_items

    if profile.get("image_format", "sysupgrade-tar") != "sysupgrade-tar":
        if not Path(image_path).is_file() or Path(image_path).stat().st_size == 0:
            raise ValueError(f"repacked image is empty: {image_path}")
        return {"dtb_compatible": [profile["supported_device"]], "verified_files": []}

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
    p_sel.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_sel.add_argument("--repo", type=Path, default=Path.cwd())
    p_sel.add_argument("--github-repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    p_sel.add_argument("--base-run-id", required=True)
    p_sel.add_argument("--out-dir", type=Path, required=True)
    p_sel.add_argument("--branch", default="main")
    p_sel.add_argument("--date", required=True)
    p_sel.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", "1"))
    p_sel.add_argument("--run-attempt", default=os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
    p_sel.add_argument("--github-ref", default=os.environ.get("GITHUB_REF", "refs/heads/main"))

    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_stage.add_argument("--repo", type=Path, default=Path.cwd())
    p_stage.add_argument("--overlay", type=Path, required=True)
    p_stage.add_argument("--tag", required=True)
    p_stage.add_argument("--manifest", type=Path, required=True)
    p_stage.add_argument("--packages-out", type=Path, required=True)
    p_stage.add_argument("--ib-dir", type=Path, default=None)
    p_stage.add_argument("--plugins-mode", choices=VALID_PLUGIN_MODES, default="auto")
    p_stage.add_argument("--plugin-overrides", default="")
    p_stage.add_argument("--plugins-meta-out", type=Path, default=None)

    p_meta = sub.add_parser("metadata")
    p_meta.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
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
    p_meta.add_argument("--plugins-meta", type=Path, default=None)
    p_meta.add_argument("--ota-source", type=Path, default=None)

    p_verify = sub.add_parser("verify")
    p_verify.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_verify.add_argument("--repo", type=Path, default=Path.cwd())
    p_verify.add_argument("--image", type=Path, required=True)
    p_verify.add_argument("--tag", required=True)
    p_verify.add_argument("--manifest", type=Path, default=None)
    p_verify.add_argument("--fwtool", type=Path, default=None)
    p_verify.add_argument("--overlay-dir", type=Path, default=None)
    p_verify.add_argument("--plugins-meta", type=Path, default=None)

    p_ib = sub.add_parser("patch-ib")
    p_ib.add_argument("--device", default=os.environ.get("WRT_PROFILE", "AP3000M"))
    p_ib.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    p_ib.add_argument("--tree", type=Path, default=Path.cwd())

    args = parser.parse_args()
    if args.cmd == "select-base":
        info = select_base_run(
            args.github_repo,
            args.base_run_id,
            args.out_dir,
            device=args.device,
            repo=args.repo,
            branch=args.branch,
        )
        tag = (
            f"{args.device}-{info['source_info']}-{info['source_branch']}-repack-"
            f"{args.date}-{number(args.run_id)}-{number(args.run_attempt)}"
        )
        if args.github_ref != "refs/heads/main":
            tag = "preview-" + tag
        if os.environ.get("GITHUB_ENV"):
            with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as fh:
                fh.write(f"IB_DIR={info['ib_dir']}\n")
                fh.write(f"MANIFEST_FILE={info['manifest']}\n")
                fh.write(f"REPACK_TAG={tag}\n")
                fh.write(f"IMAGE_DEVICE={info['image_device']}\n")
                fh.write(f"MODEL_ID={info['model_id']}\n")
                fh.write(f"SOURCE_INFO={info['source_info']}\n")
                fh.write(f"SOURCE_BRANCH={info['source_branch']}\n")
                fh.write(f"BASE_ATTEMPT={info['base_attempt']}\n")
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
                fh.write(f"repack_tag={tag}\n")
                fh.write(f"image_device={info['image_device']}\n")
        print(
            f"Verified {args.device} base run {info['base_run_id']} attempt {info['base_attempt']} "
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
        staged = stage_overlay(args.repo, args.overlay, args.tag, device=args.device, ib_dir=args.ib_dir)
        plugins_info = stage_all_external_plugins(
            args.repo,
            args.overlay,
            device=args.device,
            default_mode=args.plugins_mode,
            overrides=args.plugin_overrides,
        )
        if args.plugins_meta_out is not None:
            device_assets.write_text(args.plugins_meta_out, json.dumps(plugins_info, indent=2) + "\n")
        pkgs = packages_from_manifest(args.manifest, ib_defaults=ib_defaults)
        device_assets.write_text(args.packages_out, " ".join(pkgs) + "\n")
        any_synced = any(entry.get("commit") for entry in plugins_info.values())
        ota_synced = bool((plugins_info.get("zwrt-ota") or {}).get("commit"))
        if os.environ.get("GITHUB_ENV"):
            with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as fh:
                fh.write(f"ANY_PLUGIN_SYNCED={'true' if any_synced else 'false'}\n")
                fh.write(f"OTA_PLUGIN_SYNCED={'true' if ota_synced else 'false'}\n")
        notes_parts = [
            f"{k} {v['commit'][:12]} ({v['mode']}, {len(v['files'])} files)"
            for k, v in plugins_info.items()
            if v.get("commit")
        ]
        extra_note = (", " + ", ".join(notes_parts)) if notes_parts else ""
        print(f"Staged {len(staged)} {args.device} runtime files and {len(pkgs)} package specs from manifest{extra_note}.")
    elif args.cmd == "metadata":
        plugins_info = None
        if args.plugins_meta is not None and args.plugins_meta.is_file():
            plugins_info = json.loads(args.plugins_meta.read_text(encoding="utf-8"))
        digest = write_ota_metadata(
            args.upload_dir,
            args.image,
            args.tag,
            repo=args.repo,
            device=args.device,
            manifest_path=args.manifest,
            config_path=args.config,
            ci_commit=args.ci_commit or None,
            notes_path=args.notes_out,
            base_run_id=args.base_run_id or None,
            base_attempt=args.base_attempt or None,
            source_info=args.source_info or None,
            source_branch=args.source_branch or None,
            ref_name=args.ref_name or None,
            plugins_info=plugins_info,
            ota_source=args.ota_source,
        )
        print(f"Generated OTA metadata, provenance and sha256sums for {args.image.name} (sha256={digest[:16]}...)")
    elif args.cmd == "verify":
        plugins_info = None
        if args.plugins_meta is not None and args.plugins_meta.is_file():
            plugins_info = json.loads(args.plugins_meta.read_text(encoding="utf-8"))
        evidence = verify_repacked_image(
            args.repo,
            args.image,
            args.tag,
            device=args.device,
            manifest_path=args.manifest,
            fwtool_path=args.fwtool,
            overlay_dir=args.overlay_dir,
            plugins_meta=plugins_info,
        )
        print(f"Verified repacked {args.device} image DTB {evidence['dtb_compatible']} and {len(evidence['verified_files'])} files.")
    elif args.cmd == "patch-ib":
        profile = profile_registry.load_profile(args.repo, args.device)
        changed = patch_single_device_imagebuilder(
            args.tree,
            image_device=profile["image_device"],
            ib_device_mk=profile.get("ib_device_mk"),
        )
        state = "patched" if changed else "already patched"
        print(f"Single-device ImageBuilder rules for {args.device} ({profile['image_device']}): {state}.")


if __name__ == "__main__":
    main()
