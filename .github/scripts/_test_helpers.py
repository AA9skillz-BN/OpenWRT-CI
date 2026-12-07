"""Shared paths, module loader, and shell-test helpers for .github/scripts tests."""
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

SCRIPTS_DIR = Path(__file__).resolve().parent
REPO = SCRIPTS_DIR.parent.parent
BASH = shutil.which("bash") or ("C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else None)
JQ = os.environ.get("OTA_TEST_JQ") or shutil.which("jq")
UCODE = os.environ.get("UCODE_TEST_BIN") or shutil.which("ucode")
NODE = shutil.which("node")
FM350_COMMON = REPO / "Devices/AP3000M/files/fm350/fm350-common.sh"


def load_module(path_or_name, module_name=None):
    """Load a hyphenated script module from .github/scripts/ or a repo-relative path."""
    target = Path(path_or_name)
    if not target.is_absolute():
        candidate = SCRIPTS_DIR / target
        if candidate.is_file():
            target = candidate
        elif (SCRIPTS_DIR / f"{path_or_name}.py").is_file():
            target = SCRIPTS_DIR / f"{path_or_name}.py"
        else:
            target = REPO / target
    name = module_name or target.stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_lf(path, text):
    """Write UTF-8 text with LF newlines (compatible with Python 3.9+)."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return target


def run_bash(root, script_text, *, args=(), env=None, shell=None, timeout=60, filename="test.sh"):
    """Write script_text under root and run it via bash (or a custom shell such as busybox ash)."""
    root = Path(root)
    prefix = 'TASK_TMP=$(cygpath -u "$TASK_TMP")\n' if os.name == "nt" else ""
    script = write_lf(root / filename, prefix + script_text)
    run_env = dict(
        os.environ,
        TASK_TMP=root.as_posix(),
        TASK_TMP_NATIVE=str(root),
        TASK_PYTHON=Path(sys.executable).as_posix(),
        AP3000M_FM350_COMMON=FM350_COMMON.as_posix(),
    )
    if JQ:
        run_env.setdefault("OTA_TEST_JQ", Path(JQ).as_posix())
        run_env.setdefault("TASK_JQ", Path(JQ).as_posix())
    if env:
        run_env.update(env)
    cmd = list(shell) if shell else [BASH]
    cmd.append(script.as_posix())
    cmd.extend(args)
    return subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", env=run_env, timeout=timeout)


def cached_download(url, cache_name=None, timeout=60):
    """Fetch a pinned upstream URL, reusing CI_TEST_CACHE_DIR when configured."""
    cache_dir = os.environ.get("CI_TEST_CACHE_DIR")
    if cache_dir:
        key = cache_name or hashlib.sha256(url.encode("utf-8")).hexdigest()
        cached = Path(cache_dir) / key
        if cached.is_file():
            return cached.read_bytes()
        with urllib.request.urlopen(url, timeout=timeout) as response:
            data = response.read()
        cached.parent.mkdir(parents=True, exist_ok=True)
        tmp = cached.with_name(cached.name + f".{os.getpid()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(cached)
        return data
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read()
