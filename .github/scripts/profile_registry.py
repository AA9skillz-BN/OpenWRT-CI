#!/usr/bin/env python3
"""Declarative device profile discovery and path resolution for ZWRT multi-device builds."""
import json
from pathlib import Path
import re

DEFAULT_REPO = Path(__file__).resolve().parents[2]
PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
FAST_REPACK_WORKFLOW = "FAST-REPACK.yml"


def _repo_path(repo=None):
    return Path(repo).resolve() if repo is not None else DEFAULT_REPO


def validate_profile_name(name):
    if (
        not isinstance(name, str)
        or not name
        or name.endswith(".lock")
        or not PROFILE_NAME_RE.fullmatch(name)
        or name in (".", "..")
    ):
        raise ValueError(f"unsupported device profile: {name}")
    return name


def discover_profiles(repo=None):
    """Discover all Profiles/*.json device profiles (excluding *.lock.json)."""
    root = _repo_path(repo) / "Profiles"
    profiles = {}
    if not root.is_dir():
        return profiles
    for path in sorted(root.glob("*.json")):
        if path.name.endswith(".lock.json"):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("supported_device") and data.get("image_device"):
            profiles[path.stem] = data
    return profiles


def load_profile(repo, name):
    """Load and validate a single device profile by name."""
    validate_profile_name(name)
    path = _repo_path(repo) / "Profiles" / f"{name}.json"
    if not path.is_file():
        raise ValueError(f"unsupported device profile: {name}")
    return json.loads(path.read_text(encoding="utf-8"))


def model_id(name, profile=None):
    if isinstance(profile, dict) and profile.get("model_id"):
        return str(profile["model_id"]).lower()
    return str(name).lower()


def workflow_path(name, profile=None):
    if isinstance(profile, dict) and profile.get("workflow"):
        return str(profile["workflow"])
    return f".github/workflows/{name}.yml"


def device_workflows(repo=None):
    """Return {PROFILE_NAME: '.github/workflows/<NAME>.yml'} for all declared devices."""
    return {name: workflow_path(name, data) for name, data in discover_profiles(repo).items()}


def profile_by_workflow(repo, run_path):
    """Resolve a workflow run path (optionally suffixed with @ref) to its profile name."""
    normalized = (run_path or "").split("@", 1)[0]
    for name, wf in device_workflows(repo).items():
        if wf == normalized:
            return name
    return None


def models_and_workflows(repo=None):
    """Return (models, workflows_by_model, tag_patterns) for release cleanup & draft tracking."""
    profiles = discover_profiles(repo)
    models = set()
    workflows = {}
    patterns = []
    for name, data in profiles.items():
        model = model_id(name, data)
        models.add(model)
        wf_name = Path(workflow_path(name, data)).name
        legacy = [Path(item).name for item in data.get("legacy_workflows", ())]
        allowed = []
        for candidate in (wf_name, FAST_REPACK_WORKFLOW, *legacy):
            if candidate not in allowed:
                allowed.append(candidate)
        workflows[model] = tuple(allowed)
        patterns.append((rf"^{re.escape(name)}-", model))
    return models, workflows, tuple(patterns)


def target_subtarget(profile):
    """Return (target, subtarget) from explicit profile keys or device_symbol fallback."""
    if profile.get("target") and profile.get("subtarget"):
        return str(profile["target"]), str(profile["subtarget"])
    sym = profile.get("device_symbol", "")
    match = re.match(r"^CONFIG_TARGET_DEVICE_([A-Za-z0-9-]+)_([A-Za-z0-9-]+)_DEVICE_", sym)
    if match:
        return match.group(1), match.group(2)
    raise ValueError("profile missing target/subtarget metadata")


def device_dir(repo, name, profile=None):
    root = _repo_path(repo)
    if isinstance(profile, dict) and profile.get("device_dir"):
        return root / profile["device_dir"]
    candidate = root / "Devices" / name
    if candidate.is_dir():
        return candidate
    legacy = root / "Scripts" / name
    if legacy.is_dir():
        return legacy
    return candidate


def config_path(repo, name, profile=None):
    root = _repo_path(repo)
    if isinstance(profile, dict) and profile.get("config_file"):
        return root / profile["config_file"]
    preferred = root / "Devices" / name / "config.txt"
    if preferred.is_file():
        return preferred
    return root / "Config" / f"{name}.txt"


def prepare_hook(repo, name, profile=None):
    root = _repo_path(repo)
    if profile is None:
        profile = load_profile(root, name)
    explicit = profile.get("prepare_hook")
    if explicit:
        path = root / explicit
        if not path.is_file():
            raise FileNotFoundError(f"Missing configured prepare_hook for {name}: {path}")
        return path
    for candidate in (root / "Devices" / name / "hooks/private.sh", root / "Scripts" / name / "private.sh"):
        if candidate.is_file():
            return candidate
    return None


def target_patches_dir(repo, name, profile=None):
    root = _repo_path(repo)
    if profile is None:
        profile = load_profile(root, name)
    if profile.get("target_patches_dir"):
        return root / profile["target_patches_dir"]
    return device_dir(root, name, profile) / "target-patches"


def source_lock_key(name, profile=None):
    if isinstance(profile, dict) and profile.get("source_channel"):
        return str(profile["source_channel"])
    return name


def repack_plugins(profile):
    """Return ordered list of external pure-data plugin lock keys eligible for Fast-Repack."""
    return list(profile.get("repack_plugins", ()))


def openclash_arch(profile=None):
    if isinstance(profile, dict) and profile.get("openclash_arch"):
        return str(profile["openclash_arch"])
    return "arm64"


def openclash_metadata_name(name, profile=None):
    if isinstance(profile, dict) and profile.get("openclash_metadata_name"):
        return str(profile["openclash_metadata_name"])
    return f"{model_id(name, profile)}-core.json"
