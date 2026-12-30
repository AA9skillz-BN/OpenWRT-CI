#!/usr/bin/env python3
"""Multi-device declarative build contract for ZWRT. Uses only the Python standard library."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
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

from actions_evidence import sha
from build_snapshot import replay
import device_assets
from device_image import verify_payload
import profile_registry
import toolchain_cache


class PluginIncompatible(ValueError):
    """The candidate's reviewed adaptation did not apply."""


def run(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def read_config(path):
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
        elif line.startswith("# CONFIG_") and line.endswith(" is not set"):
            values[line[2:-11]] = "n"
    return values


def write(path, text):
    device_assets.write_text(path, text)


def profile(repo, name):
    return profile_registry.load_profile(repo, name)


def merge_config(repo, tree, name, data):
    values = {}
    device_cfg = profile_registry.config_path(repo, name, data)
    for item in data.get("config_fragments", ()):
        values.update(read_config(repo / item))
    values.update(read_config(device_cfg))
    private = repo / "Config/PRIVATE.txt"
    if private.exists():
        values.update(read_config(private))
    extra_lines = []
    for raw in os.environ.get("WRT_PACKAGE", "").replace("\\n", "\n").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            if line.startswith("# CONFIG_") and line.endswith(" is not set"):
                values[line[2:-11]] = "n"
            continue
        if line.startswith("CONFIG_") and "=" in line:
            key, value = line.split("=", 1)
            values[key] = value
        else:
            extra_lines.append(line)
    for names in data.get("excluded_feed_packages", {}).values():
        for package in names:
            if values.get(f"CONFIG_PACKAGE_{package}") in ("y", "m"):
                raise ValueError(f"{package}: excluded due to upstream Kconfig recursion; review profile before enabling")
    lines = [f"{k}={v}\n" for k, v in values.items()]
    lines.extend(f"{line}\n" for line in extra_lines)
    write(tree / ".config", "".join(lines))


def remove_package(path):
    if path.is_symlink():
        path.unlink()
    elif path.exists():
        # Git packfiles may be read-only on Windows during local validation.
        def writable_remove(function, filename, _error):
            os.chmod(filename, stat.S_IWRITE | stat.S_IREAD)
            function(filename)
        shutil.rmtree(path, onerror=writable_remove)


def resolve_plugin(key, item, mode):
    revision = item["commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError(f"{key}: expected a full commit SHA")
    branch = None
    if mode == "latest":
        branch = item.get("branch")
        if branch is not None:
            if not isinstance(branch, str) or not branch:
                raise ValueError(f"{key}: invalid plugin branch")
            ref = "refs/heads/" + branch
            subprocess.run(["git", "check-ref-format", ref], check=True)
            listing = run("git", "ls-remote", "--exit-code", "--refs", "--", item["url"], ref)
        else:
            listing = run("git", "ls-remote", "--symref", "--", item["url"], "HEAD")
            refs = re.findall(r"^ref: (refs/heads/[^\s]+)\tHEAD$", listing, re.MULTILINE)
            if len(refs) != 1:
                raise ValueError(f"{key}: cannot resolve the default plugin branch; set branch explicitly")
            branch = refs[0].removeprefix("refs/heads/")
            ref = "HEAD"
        commits = re.findall(r"^([0-9a-f]{40})\t" + re.escape(ref) + r"$", listing, re.MULTILINE)
        if len(commits) != 1:
            raise ValueError(f"{key}: plugin branch did not resolve to one full commit SHA")
        revision = commits[0]
    resolved = dict(item, commit=revision)
    return resolved, {"url": item["url"], "branch": branch,
                      "locked_commit": item["commit"], "resolved_commit": revision}


def _index_feed_dirs(tree):
    by_name = {}
    feeds_root = tree / "feeds"
    if feeds_root.exists():
        for feed in feeds_root.iterdir():
            if not feed.is_dir():
                continue
            for root_dir, dirnames, _files in os.walk(feed):
                dirnames[:] = [d for d in dirnames if d != ".git"]
                for d in dirnames:
                    by_name.setdefault(d, []).append(Path(root_dir) / d)
    return by_name


def _remove_replaced_from_feeds(tree, names, feed_index=None):
    index = _index_feed_dirs(tree) if feed_index is None else feed_index
    for name in names:
        for found in index.pop(name, ()):
            if found.exists() or found.is_symlink():
                remove_package(found)
        feeds = tree / "package/feeds"
        if feeds.exists():
            for feed in feeds.iterdir():
                remove_package(feed / name)


def fetch_plugin_revision(key, item, tree, revision, *, skip_replace=False):
    if not skip_replace:
        _remove_replaced_from_feeds(tree, item["replaces"])
    dest = tree / "package" / item["directory"]
    remove_package(dest)
    dest.mkdir(parents=True)
    run("git", "init", "-q", str(dest))
    run("git", "-C", str(dest), "remote", "add", "origin", item["url"])
    subprocess.run(["git", "-C", str(dest), "fetch", "--depth=1", "origin", revision], check=True)
    run("git", "-C", str(dest), "checkout", "--detach", "FETCH_HEAD")
    if run("git", "-C", str(dest), "rev-parse", "HEAD^{commit}") != revision:
        raise ValueError(f"{key}: fetched revision mismatch")
    subdirs = item.get("subdirectories", [item["subdirectory"]] if item.get("subdirectory") else [])
    if subdirs:
        for subdir in subdirs:
            source = dest / subdir
            if not (source / "Makefile").is_file():
                raise ValueError(f"{key}: package Makefile missing: {subdir}")
            extracted = tree / "package" / subdir
            remove_package(extracted)
            shutil.copytree(source, extracted)
        remove_package(dest)


def run_hook_check(cmd):
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        if detail:
            last = detail[-1]
            missing_package_file = last.startswith("FileNotFoundError:") and (
                str(cmd[-1]) in last or str(cmd[-1]).replace("\\", "\\\\") in last)
            if last.startswith("ValueError:") or missing_package_file:
                raise PluginIncompatible(last)
        raise RuntimeError("\n".join(detail) or f"hook exited with {result.returncode}")


ZWRT_REQUIRED_FILES = {
    "zwrt": (
        "package/luci-theme-zwrt",
        (
            "Makefile",
            "ucode/template/themes/zwrt/header.ut",
            "ucode/template/themes/zwrt/footer.ut",
            "ucode/template/themes/zwrt/sysauth.ut",
            "root/usr/share/ucode/luci/zwrt/config.uc",
            "root/usr/share/luci/menu.d/luci-theme-zwrt.json",
            "root/usr/share/rpcd/ucode/zwrt-theme.uc",
            "htdocs/luci-static/resources/menu-zwrt.js",
            "htdocs/luci-static/resources/menu-zwrt.js.gz",
            "htdocs/luci-static/resources/view/zwrt/settings.js",
            "htdocs/luci-static/resources/view/zwrt/firewall.js",
            "htdocs/luci-static/resources/zwrt-theme/fw-audit.js",
            "htdocs/luci-static/resources/zwrt-theme/nft-model.js",
            "htdocs/luci-static/resources/zwrt-theme/nft-flow.js",
            "htdocs/luci-static/zwrt/zwrt.min.css",
            "htdocs/luci-static/zwrt/zwrt.min.css.gz",
            "htdocs/luci-static/zwrt/zw-ui.js.gz",
            "htdocs/luci-static/zwrt/css/firewall.css",
            "htdocs/luci-static/zwrt/css/icons.css",
        ),
    ),
    "zwrt-dash": (
        "package/luci-app-zwrt-dash",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-dash/overview.js",
            "htdocs/luci-static/resources/view/zwrt-dash/overview.css",
            "htdocs/luci-static/resources/view/zwrt-dash/ap3000m-model.png",
            "root/usr/share/luci/menu.d/luci-app-zwrt-dash.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-dash.json",
            "root/usr/share/rpcd/ucode/zwrt-dash.uc",
            "root/etc/uci-defaults/95-zwrt-dash",
            "root/usr/bin/zwrt-ledsched",
            "root/etc/init.d/zwrt-ledsched",
        ),
    ),
    "zwrt-ota": (
        "package/luci-app-zwrt-ota",
        (
            "Makefile",
            "root/usr/sbin/zwrt-ota",
            "root/usr/share/zwrt-ota/runtime-abi",
            "root/etc/config/zwrt_ota",
            "root/etc/init.d/zwrt-ota-boot",
            "root/etc/uci-defaults/99-zwrt-ota",
            "root/lib/upgrade/keep.d/luci-app-zwrt-ota",
            "root/lib/upgrade/zwrt-openclash-backup.sh",
            "root/usr/share/luci/menu.d/luci-app-zwrt-ota.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-ota.json",
            "root/usr/share/rpcd/ucode/zwrt-ota.uc",
            "htdocs/luci-static/resources/view/zwrt-ota/overview.js",
            "htdocs/luci-static/resources/view/zwrt-ota/overview.css",
        ),
    ),
    "zwrt-fancontrol": (
        "package/luci-app-zwrt-fancontrol",
        (
            "luci-app-zwrt-fancontrol/Makefile",
            "luci-app-zwrt-fancontrol/root/etc/config/zwrt_fancontrol",
            "luci-app-zwrt-fancontrol/root/etc/init.d/zwrt-fancontrol",
            "luci-app-zwrt-fancontrol/root/etc/uci-defaults/99-zwrt-fancontrol",
            "luci-app-zwrt-fancontrol/root/lib/upgrade/keep.d/luci-app-zwrt-fancontrol",
            "luci-app-zwrt-fancontrol/root/usr/share/ucode/zwrt_fan/core.uc",
            "luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fand",
            "luci-app-zwrt-fancontrol/root/usr/bin/zwrt-fanctl",
            "luci-app-zwrt-fancontrol/root/usr/bin/airpi-fanctl",
            "luci-app-zwrt-fancontrol/root/usr/share/luci/menu.d/luci-app-zwrt-fancontrol.json",
            "luci-app-zwrt-fancontrol/root/usr/share/rpcd/acl.d/luci-app-zwrt-fancontrol.json",
            "luci-app-zwrt-fancontrol/root/usr/share/rpcd/ucode/zwrt-fancontrol.uc",
            "luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.js",
            "luci-app-zwrt-fancontrol/htdocs/luci-static/resources/view/zwrt-fancontrol/overview.css",
            "airpi-gpio-fan/Makefile",
            "airpi-gpio-fan/src/Makefile",
            "airpi-gpio-fan/src/airpi-gpio-fan.c",
        ),
    ),
    "zwrt-turboacc": (
        "package/luci-app-zwrt-turboacc",
        (
            "Makefile",
            "root/etc/config/turboacc",
            "root/etc/init.d/turboacc",
            "root/etc/uci-defaults/90-zwrt-turboacc",
            "root/lib/upgrade/keep.d/luci-app-zwrt-turboacc",
            "root/usr/share/luci/menu.d/luci-app-zwrt-turboacc.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-turboacc.json",
            "root/usr/share/rpcd/ucode/zwrt-turboacc.uc",
            "root/usr/share/ucitrack/luci-app-zwrt-turboacc.json",
            "root/usr/share/ucode/zwrt_turboacc/core.uc",
            "root/usr/share/ucode/zwrt_turboacc/main.uc",
            "htdocs/luci-static/resources/view/zwrt-turboacc/overview.js",
            "htdocs/luci-static/resources/view/zwrt-turboacc/overview.css",
        ),
    ),
    "zwrt-fm350": (
        "package/luci-app-zwrt-fm350",
        (
            "Makefile",
            "rust/Cargo.toml",
            "rust/Cargo.lock",
            "root/etc/config/fm350",
            "root/etc/init.d/fm350d",
            "root/etc/init.d/fm350-usb-compat",
            "root/etc/init.d/zwrt-multiwan",
            "root/etc/hotplug.d/net/95-zwrt-usbnic",
            "root/usr/sbin/zwrt-usbnic",
            "root/usr/sbin/zwrt-wan-failover",
            "root/etc/uci-defaults/99-fm350-network",
            "root/lib/upgrade/keep.d/luci-app-zwrt-fm350",
            "root/usr/share/luci/menu.d/luci-app-zwrt-fm350.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-fm350.json",
            "root/usr/share/rpcd/ucode/fm350.uc",
            "htdocs/luci-static/resources/zwrt-fm350/fm350.css",
            "htdocs/luci-static/resources/zwrt-fm350/api.js",
            "htdocs/luci-static/resources/zwrt-fm350/oscilloscope.js",
            "htdocs/luci-static/resources/view/zwrt-fm350/overview.js",
            "htdocs/luci-static/resources/view/zwrt-fm350/dial.js",
            "htdocs/luci-static/resources/view/zwrt-fm350/sms.js",
            "htdocs/luci-static/resources/view/zwrt-fm350/diag.js",
        ),
    ),
    "zwrt-wizard": (
        "package/luci-app-zwrt-wizard",
        (
            "Makefile",
            "htdocs/luci-static/resources/zwrt-wizard/modal.js",
            "htdocs/luci-static/resources/zwrt-wizard/wizard.css",
            "htdocs/luci-static/resources/view/zwrt-wizard/launcher.js",
            "root/usr/share/luci/menu.d/luci-app-zwrt-wizard.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-wizard.json",
            "root/usr/share/rpcd/ucode/zwrt-wizard.uc",
            "root/etc/config/zwrt_wizard",
            "root/lib/upgrade/keep.d/luci-app-zwrt-wizard",
        ),
    ),
    "zwrt-behav": (
        "package/luci-app-zwrt-behav",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-behav/overview.js",
            "htdocs/luci-static/resources/view/zwrt-behav/overview.css",
            "root/usr/share/luci/menu.d/luci-app-zwrt-behav.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-behav.json",
            "root/usr/share/rpcd/ucode/zwrt-behav.uc",
            "root/usr/sbin/zwrt-behav",
            "root/etc/init.d/zwrt-behav",
            "root/etc/config/zwrt_behav",
            "root/lib/upgrade/keep.d/luci-app-zwrt-behav",
        ),
    ),
    "zwrt-files": (
        "package/luci-app-zwrt-files",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-files/overview.js",
            "htdocs/luci-static/resources/view/zwrt-files/overview.css",
            "root/www/cgi-bin/zwrt-files-io",
            "root/usr/share/luci/menu.d/luci-app-zwrt-files.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-files.json",
            "root/usr/share/rpcd/ucode/zwrt-files.uc",
            "root/etc/config/zwrt_files",
            "root/lib/upgrade/keep.d/luci-app-zwrt-files",
        ),
    ),
    "zwrt-pbr": (
        "package/luci-app-zwrt-pbr",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-pbr/overview.js",
            "htdocs/luci-static/resources/view/zwrt-pbr/overview.css",
            "root/usr/share/luci/menu.d/luci-app-zwrt-pbr.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-pbr.json",
            "root/usr/share/rpcd/ucode/zwrt-pbr.uc",
            "root/usr/sbin/zwrt-pbr",
            "root/etc/init.d/zwrt-pbr",
            "root/etc/hotplug.d/iface/92-zwrt-pbr",
            "root/etc/config/zwrt_pbr",
            "root/lib/upgrade/keep.d/luci-app-zwrt-pbr",
        ),
    ),
    "zwrt-ai": (
        "package/luci-app-zwrt-ai",
        (
            "Makefile",
            "htdocs/luci-static/resources/zwrt-ai/drawer.js",
            "htdocs/luci-static/resources/zwrt-ai/ai.css",
            "htdocs/luci-static/resources/view/zwrt-ai/overview.js",
            "root/usr/share/luci/menu.d/luci-app-zwrt-ai.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-ai.json",
            "root/usr/share/rpcd/ucode/zwrt-ai.uc",
            "root/etc/config/zwrt_ai",
            "root/lib/upgrade/keep.d/luci-app-zwrt-ai",
        ),
    ),
    "zwrt-store": (
        "package/luci-app-zwrt-store",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-store/overview.js",
            "htdocs/luci-static/resources/view/zwrt-store/overview.css",
            "root/usr/sbin/zwrt-store",
            "root/www/cgi-bin/zwrt-store-upload",
            "root/etc/uci-defaults/99-zwrt-store",
            "root/usr/share/zwrt-store/catalog.json",
            "root/usr/share/luci/menu.d/luci-app-zwrt-store.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-store.json",
            "root/usr/share/rpcd/ucode/zwrt-store.uc",
            "root/etc/config/zwrt_store",
            "root/lib/upgrade/keep.d/luci-app-zwrt-store",
        ),
    ),
    "zwrt-fix": (
        "package/luci-app-zwrt-fix",
        (
            "Makefile",
            "htdocs/luci-static/resources/view/zwrt-fix/overview.js",
            "htdocs/luci-static/resources/view/zwrt-fix/overview.css",
            "root/usr/sbin/zwrt-fix",
            "root/etc/init.d/zwrt-fix",
            "root/etc/uci-defaults/99-zwrt-fix",
            "root/usr/share/luci/menu.d/luci-app-zwrt-fix.json",
            "root/usr/share/rpcd/acl.d/luci-app-zwrt-fix.json",
            "root/usr/share/rpcd/ucode/zwrt-fix.uc",
            "root/etc/config/zwrt_fix",
            "root/lib/upgrade/keep.d/luci-app-zwrt-fix",
        ),
    ),
}

BUILTIN_VALIDATED_PLUGINS = frozenset((*ZWRT_REQUIRED_FILES, "openclash"))


INSTALL_BLOCK_RE = re.compile(r"(?ms)^define Package/[^\n]+/install\n(.*?)^endef\b")
UNESCAPED_INSTALL_SHELL_VAR_RE = re.compile(r"(?<!\$)\$\$(?!\$)[A-Za-z_{]")


def _check_makefile_install_blocks(pkg_root, required_paths):
    for rel in required_paths:
        if rel == "Makefile" or rel.endswith("/Makefile"):
            mk = pkg_root / rel
            text = mk.read_text(encoding="utf-8")
            for match in INSTALL_BLOCK_RE.finditer(text):
                if UNESCAPED_INSTALL_SHELL_VAR_RE.search(match.group(1)):
                    raise PluginIncompatible(
                        f"{pkg_root.name}/{rel}: Package/.../install contains single-escaped $$ shell variable "
                        "(corrupted by OpenWrt BuildPackage double-expansion)"
                    )


def default_plugin_validator(repo, profile_name, key, probe_tree, _mode=None):
    if key in ZWRT_REQUIRED_FILES:
        rel_root, required = ZWRT_REQUIRED_FILES[key]
        pkg = probe_tree / rel_root
        missing = [rel for rel in required if not (pkg / rel).is_file()]
        if missing:
            raise PluginIncompatible(f"{Path(rel_root).name} missing required files: " + ", ".join(missing))
        _check_makefile_install_blocks(pkg, required)
        return
    if key == "openclash":
        pkg = probe_tree / "package/luci-app-openclash"
        if not (pkg / "Makefile").is_file() or not (pkg / "root/etc/config/openclash").is_file():
            raise PluginIncompatible("OpenClash Makefile or default config missing")
        try:
            device_assets.preserve_openclash_package_core((pkg / "Makefile").read_text(encoding="utf-8"))
        except ValueError as exc:
            raise PluginIncompatible(str(exc)) from exc
        return
    # Profile-declared plugin validation hooks (e.g. fm350 structural patch scripts).
    hooks = ()
    pkg_dir = None
    if profile_name and (Path(repo) / "Profiles" / f"{profile_name}.json").is_file():
        prof = profile_registry.load_profile(repo, profile_name)
        hooks = tuple(prof.get("plugin_hooks", {}).get(key, ()))
    locks_path = Path(repo) / "Profiles/packages.lock.json"
    if hooks and locks_path.is_file():
        locks = json.loads(locks_path.read_text(encoding="utf-8"))
        entry = locks.get(key) or {}
        pkg_dir = entry.get("subdirectory") or entry.get("directory")
    if hooks:
        target = probe_tree / "package" / (pkg_dir or key)
        for rel_hook in hooks:
            run_hook_check([sys.executable, str(Path(repo) / rel_hook), str(target)])


def append_compatibility_note(reports, note):
    device_assets.append_compatibility_note(reports, note)


def copy_plugin_targets(item, src_tree, dst_tree):
    targets = item.get("subdirectories", [item["subdirectory"]] if item.get("subdirectory") else [item["directory"]])
    for rel in targets:
        source = src_tree / "package" / rel
        if source.exists():
            dest = dst_tree / "package" / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, dest)


def install_packages(repo, tree, data, reports, profile_name=None, validator=None):
    mode = os.environ.get("WRT_PLUGIN_MODE", "locked")
    if mode not in ("locked", "latest", "auto"):
        raise ValueError("plugin mode must be locked, latest or auto")
    locks = json.loads((repo / "Profiles/packages.lock.json").read_text(encoding="utf-8"))
    validate = validator or default_plugin_validator
    snapshot = replay(repo)
    preview = snapshot["plugins"] if snapshot is not None else None
    if preview is not None and (preview["mode"] != mode or set(preview["plugins"]) != set(data["packages"])):
        raise ValueError("preview plugin mode or package set differs")
    resolve_mode = "latest" if mode in ("latest", "auto") else "locked"
    resolved, resolution = {}, {}
    if preview is None:
        if len(data["packages"]) > 1:
            with ThreadPoolExecutor(max_workers=min(6, len(data["packages"]))) as pool:
                pairs = list(pool.map(lambda k: (k, resolve_plugin(k, locks[k], resolve_mode)), data["packages"]))
        else:
            pairs = [(k, resolve_plugin(k, locks[k], resolve_mode)) for k in data["packages"]]
        for key, (res_item, res_meta) in pairs:
            resolved[key], resolution[key] = res_item, res_meta
            resolution[key]["effective_mode"] = resolve_mode
    else:
        for key in data["packages"]:
            entry = preview["plugins"][key]
            item = locks[key]
            effective = entry["effective_mode"]
            if entry["url"] != item["url"] or entry["locked_commit"] != item["commit"]:
                raise ValueError(f"{key}: preview package identity differs")
            if effective != resolve_mode and not (mode == "auto" and effective == "locked" and entry.get("fallback") is True):
                raise ValueError(f"{key}: preview adapter mode differs")
            revision = sha(entry["resolved_commit"])
            if effective == "locked" and revision != item["commit"]:
                raise ValueError(f"{key}: preview lock commit differs")
            resolved[key], resolution[key] = dict(item, commit=revision), entry

    all_replaces = [name for key in data["packages"] for name in resolved[key]["replaces"]]
    _remove_replaced_from_feeds(tree, all_replaces)
    for key in data["packages"]:
        print(f"Plugin {key}: {mode} {resolution[key]['branch'] or 'commit'} @ {resolved[key]['commit']}", flush=True)
    if len(data["packages"]) > 1:
        with ThreadPoolExecutor(max_workers=min(6, len(data["packages"]))) as pool:
            list(pool.map(
                lambda k: fetch_plugin_revision(k, resolved[k], tree, resolved[k]["commit"], skip_replace=True),
                data["packages"],
            ))
    else:
        for key in data["packages"]:
            fetch_plugin_revision(key, resolved[key], tree, resolved[key]["commit"], skip_replace=True)

    provenance = {}
    for key in data["packages"]:
        item = resolved[key]
        revision = item["commit"]
        locked_revision = locks[key]["commit"]
        if preview is not None and resolution[key].get("fallback"):
            entry = resolution[key]
            append_compatibility_note(
                reports, f"- 插件 `{key}`：预检中上游提交 `{sha(entry['candidate_commit'])[:12]}` 适配失败"
                f"（{entry['fallback_reason']}），按预检复用锁版本 `{revision[:12]}`。",
            )
        if mode == "auto" and preview is None:
            with tempfile.TemporaryDirectory() as probe_dir:
                probe_tree = Path(probe_dir)
                copy_plugin_targets(item, tree, probe_tree)
                try:
                    validate(repo, profile_name, key, probe_tree, "latest")
                except PluginIncompatible as exc:
                    reason = str(exc).strip() or exc.__class__.__name__
                    print(f"::warning::Plugin {key}: latest @ {revision[:12]} failed adaptation check "
                          f"({reason}); falling back to verified lock @ {locked_revision[:12]}", flush=True)
                    fetch_plugin_revision(key, locks[key], tree, locked_revision, skip_replace=True)
                    item = dict(locks[key], commit=locked_revision)
                    resolution[key].update({
                        "candidate_commit": revision,
                        "resolved_commit": locked_revision,
                        "effective_mode": "locked",
                        "fallback": True,
                        "fallback_reason": reason,
                    })
                    append_compatibility_note(
                        reports,
                        f"- 插件 `{key}`：上游最新提交 `{revision[:12]}` 适配预检未通过（{reason}），已自动回退至锁版本 `{locked_revision[:12]}`。",
                    )
        provenance[key] = item
    write(reports / "plugin-resolution.json", json.dumps({"schema": 1, "mode": mode,
          "plugins": resolution}, indent=2) + "\n")
    for directory in data.get("excluded_feed_packages", {}):
        # Exclude only unused broken recipes, keeping upstream feed sources intact.
        for feed in (tree / "package/feeds").iterdir() if (tree / "package/feeds").exists() else []:
            remove_package(feed / directory)
    write(reports / "packages.lock.json", json.dumps(provenance, indent=2) + "\n")


def check_kconfig_output(output):
    # Some upstream Make/Kconfig combinations print errors but exit with status 0.
    if re.search(r"(?:^|[\s:])error:|recursive dependency detected", output, re.IGNORECASE | re.MULTILINE):
        raise ValueError("Kconfig reported errors; see build-reports/defconfig.log")


def defconfig(tree, data, reports):
    requested = read_config(tree / ".config")
    result = subprocess.run(["make", "defconfig"], cwd=tree, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, check=False)
    write(reports / "defconfig.log", result.stdout)
    print(result.stdout, end="", flush=True)
    result.check_returncode()
    check_kconfig_output(result.stdout)
    actual = read_config(tree / ".config")
    changes = {key: {"requested": value, "resolved": actual.get(key, "unavailable")}
               for key, value in requested.items()
               if key.startswith("CONFIG_PACKAGE_") and value in ("y", "m")
               and actual.get(key) != value}
    write(reports / "config-resolution.json", json.dumps(changes, indent=2) + "\n")
    for key, change in sorted(changes.items()):
        print(f"::warning::{key}: requested {change['requested']}, resolved {change['resolved']}")
    check_config(tree, data)


def check_config(tree, data):
    cfg = read_config(tree / ".config")
    expected = data.get("device_symbol")
    if expected:
        devices = {k for k, v in cfg.items() if k.startswith("CONFIG_TARGET_DEVICE_")
                   and "_DEVICE_" in k and v == "y"}
        if devices != {expected}:
            raise ValueError(f"expected only {expected}; got {sorted(devices)}")
    target, subtarget = profile_registry.target_subtarget(data)
    required = [
        f"CONFIG_TARGET_{target}",
        f"CONFIG_TARGET_{target}_{subtarget}",
        "CONFIG_CCACHE",
        *[f"CONFIG_PACKAGE_{p}" for p in data["required_packages"]],
    ]
    missing = [key for key in required if cfg.get(key) != "y"]
    if missing:
        raise ValueError("defconfig dropped required options: " + ", ".join(missing))


def verify_image(tree, data, reports, repo=None):
    target_name, subtarget_name = profile_registry.target_subtarget(data)
    target_rel = f"{target_name}/{subtarget_name}"
    target = tree / "bin/targets" / target_name / subtarget_name
    image_glob = data.get("image_glob") or f"*{data['image_device']}*-sysupgrade.bin"
    images = list(target.glob(image_glob))
    if len(images) != 1:
        raise ValueError(f"expected exactly one sysupgrade image, got {images}")
    image = images[0]
    end = image.name.index(data["image_device"]) + len(data["image_device"])
    manifest = image.with_name(image.name[:end] + ".manifest")
    if not manifest.is_file():
        prefix = image.name[:end - len(data["image_device"])].removesuffix("-")
        generic = image.with_name(prefix + ".manifest")
        if not generic.is_file():
            raise ValueError(f"missing matching manifest: {manifest} or {generic}")
        check_config(tree, data)
        manifest = generic
    installed = {line.split()[0] for line in manifest.read_text().splitlines() if line.strip()}
    missing = set(data["required_packages"]) - installed
    if missing:
        raise ValueError("manifest missing: " + ", ".join(sorted(missing)))

    image_format = data.get("image_format", "sysupgrade-tar")
    supported = [data["supported_device"]]
    if image_format == "sysupgrade-tar":
        with tarfile.open(image) as archive:
            members = archive.getmembers()
            kernels = [m for m in members if m.isfile() and m.name.endswith("/kernel") and m.size > 0]
            roots = [m for m in members if m.isfile() and m.name.endswith("/root") and m.size > 0]
            if len(kernels) != 1 or len(roots) != 1:
                raise ValueError("sysupgrade must contain a nonempty kernel and root filesystem")
            if kernels[0].name.rsplit("/", 1)[0] != roots[0].name.rsplit("/", 1)[0]:
                raise ValueError("kernel/root belong to different sysupgrade directories")
            verify_payload(archive, kernels[0], roots[0], data,
                           repo or Path(os.environ["GITHUB_WORKSPACE"]), reports, tree=tree)
        fwtool = tree / "staging_dir/host/bin/fwtool"
        metadata = reports / "image-metadata.json"
        subprocess.run([str(fwtool), "-i", str(metadata), str(image)], check=True)
        meta = json.loads(metadata.read_text())
        supported = meta.get("new_supported_devices", meta.get("supported_devices", []))
        if data["supported_device"] not in supported:
            raise ValueError(f"wrong supported_devices: {supported}")
        if meta.get("version", {}).get("target") != target_rel:
            raise ValueError("image metadata has the wrong target")
    elif image.stat().st_size == 0:
        raise ValueError(f"sysupgrade image is empty: {image}")

    write(reports / "verified-image.json", json.dumps({"image": image.name,
          "manifest": manifest.name, "target": target_rel, "supported_devices": supported}, indent=2) + "\n")
    return image, manifest


def package_ota_update(repo, upload, tag, name="AP3000M", *, ota_source=None):
    return device_assets.write_ota_update_assets(repo, upload, tag, name=name, ota_source=ota_source)


# Compact provenance files published on GitHub Releases; heavy diagnostics
# (build-inputs.json, toolchain-inputs.json, verified-payload.json, etc.) stay in build-reports Artifact.
RELEASE_PROVENANCE_FILES = (
    "source-commit.txt",
    "ci-commit.txt",
    "feeds.buildinfo",
    "source-lock.json",
    "packages.lock.json",
    "plugin-resolution.json",
    "openclash-core.json",
    "target-patches.json",
    "compatibility.txt",
)


def package(tree, repo, name, data, reports):
    check_config(tree, data)
    image, manifest = verify_image(tree, data, reports, repo)
    upload = tree / "upload"
    upload.mkdir(exist_ok=True)
    tag = os.environ["WRT_RELEASE_TAG"]
    shutil.copy2(tree / ".config", upload / f"Config-{tag}.txt")
    branch = os.environ["WRT_BRANCH"].replace("/", "-")
    suffix = image.suffix or ".bin"
    outname = f"{image.stem}-{os.environ['WRT_INFO']}-{branch}-{os.environ['WRT_DATE']}{suffix}"
    shutil.copy2(image, upload / outname)
    shutil.copy2(manifest, upload / manifest.name)
    if data.get("ota", {}).get("enabled", True):
        ota_pkg = tree / "package/luci-app-zwrt-ota"
        if ota_pkg.is_dir():
            package_ota_update(repo, upload, tag, name, ota_source=ota_pkg)
    for file in reports.iterdir():
        if file.is_file() and file.name in RELEASE_PROVENANCE_FILES:
            shutil.copy2(file, upload / file.name)
    checksums = []
    for file in sorted(upload.iterdir()):
        if file.is_file() and file.name != "sha256sums":
            with file.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(stream.read()).hexdigest()
            checksums.append(f"{digest}  {file.name}\n")
    write(upload / "sha256sums", "".join(checksums))
    model = profile_registry.model_id(name, data)
    text = (f"<!-- firmware-model: {model} -->\n"
            f"**ZWRT · {data['title']} 单机型固件**\n\n"
            f"设备：`{data['supported_device']}`\n\n"
            f"{data['release_note']}\n\n"
            f"源码：{os.environ['WRT_REPO']}\n\n分支：{os.environ['WRT_BRANCH']}\n\n"
            f"提交：`{run('git', 'rev-parse', 'HEAD', cwd=tree)}`\n\n"
            f"登录地址：{os.environ['WRT_IP']}；主机名 / Wi-Fi：{os.environ['WRT_NAME']}\n\n"
            "附件含 sysupgrade、实际配置、manifest、校验和及源码/feeds/插件版本记录。\n")
    compatibility = reports / "compatibility.txt"
    if compatibility.exists():
        text += "\n构建兼容处理：\n\n" + compatibility.read_text() + "\n"
    write(reports / "release-notes.md", text)


def download_key(tree, prefix, source, feeds, packages, config):
    recipes = {}
    for folder in ("tools", "toolchain", "include", "package", "feeds"):
        for file in sorted((tree / folder).rglob("*")):
            if ".git" in file.parts or not file.is_file():
                continue
            if file.name == "Makefile" or file.suffix == ".mk":
                recipes[file.relative_to(tree).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
    inputs = {"schema": 1, "source": source, "feeds": feeds, "packages": packages,
              "config": config, "recipes": recipes}
    return prefix + "-dl-v2-" + toolchain_cache.json_digest(inputs)


def cargo_lock_digests(tree):
    return {
        path.relative_to(tree).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted((tree / "package").rglob("Cargo.lock")) if path.is_file()
    }


def verify_cargo_locks(tree, reports):
    path = reports / "cargo-locks.json"
    before = json.loads(path.read_text(encoding="utf-8"))
    after = cargo_lock_digests(tree)
    if before != after:
        changed = [name for name in sorted(before.keys() | after.keys()) if before.get(name) != after.get(name)]
        raise ValueError(f"Cargo.lock changed during build: {', '.join(changed)}")
    print(f"Verified {len(after)} unchanged source Cargo.lock files", flush=True)


def cache_keys(repo, tree, name, reports):
    data = profile(repo, name)
    target_name, _subtarget = profile_registry.target_subtarget(data)
    feeds = {p.name: run("git", "rev-parse", "HEAD", cwd=p)
             for p in sorted((tree / "feeds").iterdir()) if (p / ".git").exists()}
    config = (tree / ".config").read_text()
    write(reports / "source-commit.txt", run("git", "rev-parse", "HEAD", cwd=tree) + "\n")
    write(reports / "ci-commit.txt", run("git", "rev-parse", "HEAD", cwd=repo) + "\n")
    write(reports / "feeds.buildinfo", run(str(tree / "scripts/feeds"), "list", "-fs", cwd=tree) + "\n")
    compiler = run("gcc", "-dumpfullversion")
    inputs = {"schema": 2, "device": name, "source": run("git", "rev-parse", "HEAD", cwd=tree),
              "feeds": feeds, "config": config, "runner": run("uname", "-m"),
              "os": Path("/etc/os-release").read_text(), "gcc": compiler,
              "rust": run("rustc", "-vV"), "host": (reports / "host-toolchains.txt").read_text(),
              "scripts": {}, "packages": json.loads((reports / "packages.lock.json").read_text())}
    device_folder = profile_registry.device_dir(repo, name, data)
    for folder in (repo / ".github/scripts", device_folder, repo / "Profiles"):
        if not folder.is_dir():
            continue
        for file in sorted(folder.rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts:
                if folder.name == "scripts" and file.name.startswith("test_"):
                    continue
                inputs["scripts"][str(file.relative_to(repo))] = hashlib.sha256(file.read_bytes()).hexdigest()
    # Hash only the device's target & firewall4 source patches (avoid walking 40+ unrelated OpenWrt targets).
    for folder in (tree / "target/linux" / target_name, tree / "package/network/config/firewall4"):
        if folder.is_dir():
            for file in sorted(folder.rglob("*")):
                if file.is_file():
                    inputs["scripts"]["source/" + str(file.relative_to(tree))] = hashlib.sha256(file.read_bytes()).hexdigest()
    serialized = json.dumps(inputs, sort_keys=True, ensure_ascii=False)
    write(reports / "build-inputs.json", serialized + "\n")
    staging, tool_inputs = toolchain_cache.fingerprint(tree)
    toolchain_cache.write(reports / toolchain_cache.INPUTS, {"key": staging, "inputs": tool_inputs})
    prefix = f"wrt-v2-{name.lower()}-linux-x64"
    downloads = download_key(tree, prefix, inputs["source"], feeds, inputs["packages"], config)
    ccache = hashlib.sha256((compiler + inputs["os"]).encode()).hexdigest()[:16]
    cargo_locks = cargo_lock_digests(tree)
    cargo_prefix = f"{prefix}-cargo-v2-"
    cargo_key = cargo_prefix + toolchain_cache.json_digest(cargo_locks)[:16]
    write(reports / "cargo-locks.json", json.dumps(cargo_locks, indent=2) + "\n")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"prefix={prefix}\nstaging={staging}\n"
                     f"toolchain_prefix={staging.rsplit('-', 1)[0]}\n"
                     f"ccache={prefix}-ccache-{ccache}-\n"
                     f"cargo_prefix={cargo_prefix}\ncargo={cargo_key}\n"
                     f"dl={downloads}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["merge", "packages", "check", "defconfig", "package", "cache"])
    parser.add_argument("--profile", default=os.environ.get("WRT_PROFILE"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("GITHUB_WORKSPACE", ".")))
    parser.add_argument("--tree", type=Path, default=Path.cwd())
    args = parser.parse_args()
    repo, tree = args.repo.resolve(), args.tree.resolve()
    data = profile(repo, args.profile)
    reports = Path(os.environ.get("WRT_BUILD_REPORTS") or (repo / "build-reports"))
    reports.mkdir(parents=True, exist_ok=True)
    if args.command == "merge":
        merge_config(repo, tree, args.profile, data)
    elif args.command == "packages":
        install_packages(repo, tree, data, reports, profile_name=args.profile)
    elif args.command == "check":
        check_config(tree, data)
    elif args.command == "defconfig":
        defconfig(tree, data, reports)
    elif args.command == "package":
        verify_cargo_locks(tree, reports)
        package(tree, repo, args.profile, data, reports)
    elif args.command == "cache":
        cache_keys(repo, tree, args.profile, reports)


if __name__ == "__main__":
    main()
