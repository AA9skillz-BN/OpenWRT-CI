#!/usr/bin/env python3
"""Multi-device pre-flight canary for live upstream OpenWrt/ImmortalWrt sources, plugins, and target patches."""
import argparse
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import profile_registry

REPO = Path(__file__).resolve().parents[2]


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = load_module("canary_device_build", REPO / ".github/scripts/device-build.py")
wifi_mod = load_module("canary_wifi_defaults", REPO / ".github/scripts/wifi-defaults.py")
repack_mod = load_module("canary_device_repack", REPO / ".github/scripts/device-repack.py")
openclash_mod = load_module("canary_openclash", REPO / ".github/scripts/openclash-core.py")


def fetch_bytes(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "ZWRT-OpenWRT-CI-Canary"})
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        req.add_unredirected_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def resolve_branch_head(repo_slug, branch):
    url = f"https://github.com/{repo_slug}.git"
    out = build.run("git", "ls-remote", "--exit-code", "--refs", "--", url, f"refs/heads/{branch}")
    sha = out.split()[0]
    if len(sha) != 40:
        raise ValueError(f"failed to resolve {repo_slug}@{branch}")
    return sha


def unpack_github_tar(repo_url, sha, dest, subdirs=None):
    slug = repo_url.removeprefix("https://github.com/").removesuffix(".git")
    raw = fetch_bytes(f"https://codeload.github.com/{slug}/tar.gz/{sha}", timeout=90)
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for member in tf.getmembers():
            if not member.isfile():
                continue
            parts = Path(member.name).parts[1:]
            if not parts or ".." in parts:
                continue
            if subdirs:
                if parts[0] not in subdirs:
                    continue
                target = dest / "package" / Path(*parts)
            else:
                target = dest / Path(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tf.extractfile(member).read())


def discover_source_targets(repo=REPO, sources_lock=None):
    """Discover unique source-mode build targets from Profiles/*.json + sources.lock.json."""
    profiles = profile_registry.discover_profiles(repo)
    locks = sources_lock if sources_lock is not None else json.loads(
        (repo / "Profiles/sources.lock.json").read_text(encoding="utf-8")
    )
    targets = []
    for name, prof in profiles.items():
        if prof.get("build_mode", "source") != "source":
            continue
        lock_key = profile_registry.source_lock_key(name, prof)
        if lock_key not in locks:
            continue
        entry = locks[lock_key]
        slug = entry["url"].removeprefix("https://github.com/").removesuffix(".git")
        targets.append((f"{name} 主源码", slug, entry["branch"], lock_key, name, prof))
    return targets


def discover_adapted_plugins(repo=REPO):
    """Discover every plugin with structural or profile-hook validation across declared profiles."""
    profiles = profile_registry.discover_profiles(repo)
    by_plugin = {}
    for name, prof in profiles.items():
        hooks = prof.get("plugin_hooks") or {}
        for key in prof.get("packages", ()):
            if key in build.BUILTIN_VALIDATED_PLUGINS or key in hooks:
                by_plugin.setdefault(key, []).append(name)
    return [(key, tuple(names)) for key, names in by_plugin.items()]


def check_core_rust_anchors(raw_base):
    """Validate core-tree Rust toolchain anchors when present; return True if core Rust exists."""
    try:
        rust_values = fetch_bytes(raw_base + "include/rust-values.mk").decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise
    if not re.search(r"(?m)^RUST_VERSION:=[0-9]+\.[0-9]+\.[0-9]+$", rust_values):
        raise ValueError("source include/rust-values.mk missing numeric RUST_VERSION anchor")
    tools_rust_mk = fetch_bytes(raw_base + "tools/rust/Makefile").decode("utf-8")
    if "$(eval $(call HostBuild))" not in tools_rust_mk:
        raise ValueError("source tools/rust/Makefile missing $(eval $(call HostBuild)) anchor")
    return True


def check_source_anchors(label, slug, branch, lock_key, sources_lock, head_sha=None, *, profile=None, repo=REPO, meta=None):
    locked_sha = sources_lock[lock_key]["commit"]
    head_sha = head_sha or resolve_branch_head(slug, branch)
    raw_base = f"https://raw.githubusercontent.com/{slug}/{head_sha}/"
    has_core_rust = check_core_rust_anchors(raw_base)
    if meta is not None:
        meta["core_rust"] = has_core_rust
    prof = profile or {}
    if prof.get("wifi_enabled", True):
        mac_uc = fetch_bytes(raw_base + "package/network/config/wifi-scripts/files/lib/wifi/mac80211.uc").decode("utf-8")
        wifi_mod.patch_generator(
            mac_uc,
            "TestSSID",
            "12345678",
            ap3000m_radio_defaults=(prof.get("wifi_radio_defaults") == "ap3000m" or lock_key == "AP3000M"),
        )
    sys_hook = prof.get("system_defaults_hook")
    if sys_hook:
        sys_mod = load_module(f"canary_sys_{lock_key}", Path(repo) / sys_hook)
        cg = fetch_bytes(raw_base + "package/base-files/files/bin/config_generate").decode("utf-8")
        dhcp = fetch_bytes(raw_base + "package/network/services/dnsmasq/files/dhcp.conf").decode("utf-8")
        sys_mod.patch_config_generate(cg)
        sys_mod.patch_dhcp_conf(dhcp)
    if prof.get("ib_device_mk") or slug == "immortalwrt/immortalwrt":
        with tempfile.TemporaryDirectory() as temporary:
            tree = Path(temporary)
            files = ["include/image.mk"]
            ib_mk = prof.get("ib_device_mk", "target/linux/mediatek/image/filogic.mk")
            if ib_mk:
                files.append(ib_mk)
            for name in files:
                path = tree / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fetch_bytes(raw_base + name))
            repack_mod.patch_single_device_imagebuilder(
                tree,
                image_device=prof.get("image_device", "airpi_ap3000m"),
                ib_device_mk=ib_mk,
            )
    return locked_sha, head_sha


def check_packages_feed_anchors(sources_lock, *, require_rust=False):
    first_key = next(iter(sources_lock))
    feed = sources_lock[first_key]["feeds"]["packages"]
    slug = feed["url"].removeprefix("https://github.com/").removesuffix(".git")
    locked_sha = feed["commit"]
    head_sha = resolve_branch_head(slug, sources_lock[first_key].get("branch", "master"))
    raw_base = f"https://raw.githubusercontent.com/{slug}/{head_sha}/"
    py_mk = fetch_bytes(raw_base + "lang/python/python3/Makefile").decode("utf-8")
    if "--enable-optimizations" not in py_mk and "--disable-optimizations" not in py_mk:
        raise ValueError("feeds/packages python3/Makefile missing host PGO flag anchor")
    if require_rust:
        rust_mk = fetch_bytes(raw_base + "lang/rust/Makefile").decode("utf-8")
        if not re.search(r"(?m)^PKG_VERSION:=[0-9]+\.[0-9]+\.[0-9]+$", rust_mk):
            raise ValueError("feeds/packages rust/Makefile missing numeric PKG_VERSION anchor")
        if "$(eval $(call HostBuild))" not in rust_mk:
            raise ValueError("feeds/packages rust/Makefile missing $(eval $(call HostBuild)) anchor")
    return slug, locked_sha, head_sha


def run_canary(repo=REPO):
    sources_lock = json.loads((repo / "Profiles/sources.lock.json").read_text(encoding="utf-8"))
    packages_lock = json.loads((repo / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    openclash_lock = json.loads((repo / "Profiles/openclash-core.lock.json").read_text(encoding="utf-8"))
    profiles = profile_registry.discover_profiles(repo)
    results = []

    core_rust_flags = []
    for label, slug, branch, lock_key, _profile_name, prof in discover_source_targets(repo, sources_lock):
        head_short = "HEAD"
        source_meta = {}
        try:
            head_sha = resolve_branch_head(slug, branch)
            head_short = head_sha[:12]
            locked_sha, _ = check_source_anchors(
                label, slug, branch, lock_key, sources_lock, head_sha=head_sha,
                profile=prof, repo=repo, meta=source_meta,
            )
            detail = "锚点、核心 Rust 工具链与默认生成契约正常" if source_meta.get("core_rust") else "锚点与默认生成契约正常"
            results.append({"category": "source", "target": f"{label} ({slug}@{branch})",
                            "locked": locked_sha[:12], "latest": head_short, "ok": True, "detail": detail})
        except Exception as exc:
            results.append({"category": "source", "target": f"{label} ({slug}@{branch})",
                            "locked": sources_lock[lock_key]["commit"][:12], "latest": head_short,
                            "ok": False, "detail": str(exc)})
        if "core_rust" in source_meta:
            core_rust_flags.append(source_meta["core_rust"])

    if sources_lock:
        first_key = next(iter(sources_lock))
        require_feed_rust = not (core_rust_flags and all(core_rust_flags))
        try:
            feed_slug, feed_locked, feed_head = check_packages_feed_anchors(
                sources_lock, require_rust=require_feed_rust
            )
            detail = (
                "python3/Makefile 与 rust/Makefile 宿主工具锚点正常"
                if require_feed_rust
                else "python3/Makefile 宿主工具锚点正常（Rust 工具链已由主源码接管）"
            )
            results.append({"category": "feed", "target": f"packages feed ({feed_slug})",
                            "locked": feed_locked[:12], "latest": feed_head[:12],
                            "ok": True, "detail": detail})
        except Exception as exc:
            target = "packages feed (python3/rust)" if require_feed_rust else "packages feed (python3)"
            results.append({"category": "feed", "target": target,
                            "locked": sources_lock[first_key]["feeds"]["packages"]["commit"][:12],
                            "latest": "HEAD", "ok": False, "detail": str(exc)})

    for key, prof_names in discover_adapted_plugins(repo):
        item = packages_lock[key]
        locked_sha = item["commit"]
        head_short = "HEAD"
        try:
            resolved, meta = build.resolve_plugin(key, item, "latest")
            head_sha = resolved["commit"]
            head_short = head_sha[:12]
            with tempfile.TemporaryDirectory() as tmp:
                probe_tree = Path(tmp)
                subdirs = item.get("subdirectories", [item["subdirectory"]] if item.get("subdirectory") else None)
                if subdirs:
                    unpack_github_tar(item["url"], head_sha, probe_tree, subdirs=subdirs)
                else:
                    unpack_github_tar(item["url"], head_sha, probe_tree / "package" / item["directory"])
                for prof in prof_names:
                    with tempfile.TemporaryDirectory() as prof_tmp:
                        prof_tree = Path(prof_tmp)
                        shutil.copytree(probe_tree / "package", prof_tree / "package")
                        build.default_plugin_validator(repo, prof, key, prof_tree, "latest")
            results.append({"category": "plugin", "target": f"{key} ({','.join(prof_names)})",
                            "locked": locked_sha[:12], "latest": head_sha[:12],
                            "ok": True, "detail": f"分支 {meta['branch']} 适配校验通过"})
        except build.PluginIncompatible as exc:
            results.append({"category": "plugin", "target": f"{key} ({','.join(prof_names)})",
                            "locked": locked_sha[:12], "latest": head_short,
                            "ok": False, "detail": f"适配不兼容，auto 选择锁版本：{exc}"})
        except Exception as exc:
            results.append({"category": "plugin", "target": f"{key} ({','.join(prof_names)})",
                            "locked": locked_sha[:12], "latest": head_short,
                            "ok": False, "detail": f"无法完成插件预检（{type(exc).__name__}）：{exc}"})

    openclash_arches = sorted({
        profile_registry.openclash_arch(prof)
        for prof in profiles.values()
        if "openclash" in prof.get("packages", ())
    }) or ["arm64"]
    for arch in openclash_arches:
        spec = openclash_mod.arch_spec(arch)
        locked_entry = openclash_mod.extract_arch_lock(openclash_lock, arch)
        try:
            mihomo = openclash_mod.resolve(openclash_lock, "latest", arch=arch)
            results.append({"category": "binary", "target": f"MetaCubeX/mihomo ({spec['label']} core)",
                            "locked": locked_entry["tag"], "latest": mihomo["tag"],
                            "ok": True, "detail": f"SHA-256 摘要已就绪 ({mihomo['asset']})"})
        except Exception as exc:
            results.append({"category": "binary", "target": f"MetaCubeX/mihomo ({spec['label']} core)",
                            "locked": locked_entry.get("tag", "unknown"), "latest": "latest",
                            "ok": False, "detail": f"auto 模式将自动回退锁版本；原因: {exc}"})

    return {"schema": 1, "all_ok": all(r["ok"] for r in results), "results": results}


def format_markdown(report):
    status_headline = ("✅ 已覆盖的上游适配预检全部通过" if report["all_ok"] else
                       "⚠️ 上游适配预检未全部通过。仅插件适配不兼容可触发 `PLUGIN_MODE=auto` 回退")
    lines = [
        "## 上游源码与插件适配巡检报告 (Upstream Canary)",
        "",
        status_headline,
        "",
        "| 类别 | 检查目标 | 当前锁版本 | 上游最新 | 状态 | 说明 |",
        "| :--- | :--- | :--- | :--- | :---: | :--- |",
    ]
    for item in report["results"]:
        badge = "✅ 通过" if item["ok"] else "⚠️ 漂移"
        detail = item["detail"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| `{item['category']}` | {item['target']} | `{item['locked']}` | `{item['latest']}` | {badge} | {detail} |")
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", type=Path, default=None)
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    parser.add_argument("--fail-on-drift", action="store_true")
    args = parser.parse_args()
    report = run_canary(REPO)
    md = format_markdown(report)
    print(md)
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.write_text(md, encoding="utf-8")
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as stream:
            stream.write(md)
    if args.fail_on_drift and not report["all_ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
