#!/usr/bin/env python3
"""Generate Top-N installed package & firmware image size audit reports."""
import argparse
import json
import os
from pathlib import Path


def fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MiB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes} B"


def parse_manifest(manifest_path: Path) -> dict[str, str]:
    pkgs: dict[str, str] = {}
    for raw in manifest_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or " - " not in line:
            continue
        name, ver = line.split(" - ", 1)
        name = name.strip()
        if name:
            pkgs[name] = ver.strip()
    return pkgs


def index_package_archives(bin_dir: Path, manifest_pkgs: dict[str, str]) -> dict[str, tuple[int, str]]:
    """Map manifest package names to (archive_bytes, relative_path) for both .ipk and .apk."""
    found: dict[str, tuple[int, str]] = {}
    if not bin_dir.is_dir():
        return found

    for ext in ("*.ipk", "*.apk"):
        for arch_file in sorted(bin_dir.rglob(ext)):
            if not arch_file.is_file():
                continue
            fname = arch_file.name
            stem = fname[:-4]
            matched_name = None
            if fname.endswith(".ipk") and "_" in stem:
                cand = stem.split("_", 1)[0]
                if cand in manifest_pkgs:
                    matched_name = cand
            elif fname.endswith(".apk"):
                for pkg_name, ver in manifest_pkgs.items():
                    if ver and stem == f"{pkg_name}-{ver}":
                        matched_name = pkg_name
                        break
                if matched_name is None:
                    # Fallback prefix match for version suffix differences (e.g. -r1)
                    for pkg_name in sorted(manifest_pkgs, key=len, reverse=True):
                        if stem.startswith(pkg_name + "-") and len(stem) > len(pkg_name) + 1 and stem[len(pkg_name) + 1].isdigit():
                            matched_name = pkg_name
                            break
            if matched_name:
                size = arch_file.stat().st_size
                rel = arch_file.relative_to(bin_dir).as_posix()
                prev = found.get(matched_name)
                if prev is None or size > prev[0]:
                    found[matched_name] = (size, rel)
    return found


def find_image_manifest(targets_dir: Path) -> Path | None:
    """Locate the compiled firmware .manifest, skipping repository index files like Packages.manifest."""
    if not targets_dir.is_dir():
        return None
    candidates = [
        p for p in sorted(targets_dir.rglob("*.manifest"))
        if p.is_file()
        and p.name != "Packages.manifest"
        and "packages" not in p.relative_to(targets_dir).parts
    ]
    if not candidates:
        return None
    for cand in candidates:
        if any(cand.parent.glob("*sysupgrade*")):
            return cand
    return candidates[0]


def build_report(tree: Path, top_n: int = 20) -> dict:
    bin_dir = tree / "bin"
    targets_dir = bin_dir / "targets"
    manifest_path = find_image_manifest(targets_dir)
    manifest_pkgs: dict[str, str] = {}
    manifest_rel = None
    if manifest_path is not None:
        manifest_rel = manifest_path.relative_to(tree).as_posix()
        manifest_pkgs = parse_manifest(manifest_path)

    archive_map = index_package_archives(bin_dir, manifest_pkgs)
    ranked = sorted(
        (
            {
                "name": name,
                "version": manifest_pkgs.get(name, ""),
                "size_bytes": size,
                "archive": rel,
            }
            for name, (size, rel) in archive_map.items()
        ),
        key=lambda x: (-x["size_bytes"], x["name"]),
    )

    images = []
    if (bin_dir / "targets").is_dir():
        for img in sorted((bin_dir / "targets").rglob("*sysupgrade*")):
            if img.is_file() and img.suffix in (".bin", ".tar", ".gz", ".itb"):
                images.append({
                    "name": img.name,
                    "size_bytes": img.stat().st_size,
                    "path": img.relative_to(tree).as_posix(),
                })

    total_pkg_bytes = sum(item["size_bytes"] for item in ranked)
    return {
        "manifest": manifest_rel,
        "installed_count": len(manifest_pkgs),
        "matched_archive_count": len(ranked),
        "total_archive_bytes": total_pkg_bytes,
        "images": images,
        "top_packages": ranked[:top_n],
    }


def render_markdown(report: dict) -> str:
    lines = ["## Firmware & Package Size Audit", ""]
    if report["images"]:
        lines.append("### Firmware Images")
        for img in report["images"]:
            lines.append(f"- `{img['name']}`: **{fmt_size(img['size_bytes'])}** ({img['size_bytes']} B)")
        lines.append("")

    lines.append(
        f"Installed manifest packages: **{report['installed_count']}** "
        f"(matched archives: **{report['matched_archive_count']}**, "
        f"sum: **{fmt_size(report['total_archive_bytes'])}**)"
    )
    lines.append("")

    top = report["top_packages"]
    if top:
        lines.append(f"### Top {len(top)} Largest Installed Packages (compressed archive size)")
        lines.append("")
        lines.append("| # | Package | Size | Version |")
        lines.append("| ---: | :--- | ---: | :--- |")
        for idx, item in enumerate(top, 1):
            lines.append(f"| {idx} | `{item['name']}` | {fmt_size(item['size_bytes'])} | `{item['version']}` |")
    else:
        lines.append("_No compiled package archives matched the target manifest._")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=Path.cwd())
    parser.add_argument("--report-dir", type=Path, required=True)
    parser.add_argument("--top", type=int, default=20)
    args = parser.parse_args()

    args.report_dir.mkdir(parents=True, exist_ok=True)
    report = build_report(args.tree, top_n=args.top)
    md = render_markdown(report)

    (args.report_dir / "package-sizes.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (args.report_dir / "package-sizes.md").write_text(md, encoding="utf-8")

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write("\n" + md)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
