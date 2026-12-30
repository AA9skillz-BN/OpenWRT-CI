"""Inspect the DTB and squashfs carried by the actual sysupgrade archive."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import device_assets


def output(*args):
    return subprocess.check_output(args, text=True).strip()


def check_dtb(dtb, data):
    def prop(node, name, kind="s"):
        return output("fdtget", "-t", kind, str(dtb), node, name).split()

    compatible = prop("/", "compatible")
    if data["supported_device"] not in compatible:
        raise ValueError(f"kernel DTB has wrong compatible: {compatible}")
    if data.get("ubi_reg"):
        pending, partitions = ["/"], []
        while pending:
            node = pending.pop()
            children = output("fdtget", "-l", str(dtb), node).split()
            for child in children:
                path = node.rstrip("/") + "/" + child
                pending.append(path)
                if child.startswith("partition@") and prop(path, "label") == ["ubi"]:
                    partitions.append([int(cell, 16) for cell in prop(path, "reg", "x")])
        if partitions != [data["ubi_reg"]]:
            raise ValueError(f"kernel DTB has wrong UBI layout: {partitions}")
    return compatible


def verify_payload(archive, kernel, root, data, repo, reports, tree=None):
    with tempfile.TemporaryDirectory(prefix="verify-image-") as directory:
        temp = Path(directory)
        kernel_file, root_file = temp / "kernel.itb", temp / "root.squashfs"
        for member, dest in ((kernel, kernel_file), (root, root_file)):
            with archive.extractfile(member) as source, dest.open("wb") as stream:
                shutil.copyfileobj(source, stream)
        # Read the default FIT configuration, rather than guessing DTB index 1.
        config = output("fdtget", "-t", "s", str(kernel_file), "/configurations", "default")
        fdt = output("fdtget", "-t", "s", str(kernel_file), "/configurations/" + config, "fdt")
        images = output("fdtget", "-l", str(kernel_file), "/images").split()
        if fdt not in images:
            raise ValueError("default FIT configuration has no matching DTB")
        dtb = temp / "device.dtb"
        subprocess.run(["dumpimage", "-T", "flat_dt", "-p", str(images.index(fdt)),
                        "-o", str(dtb), str(kernel_file)], check=True)
        compatible = check_dtb(dtb, data)
        forbidden = data.get("forbidden_files", [])
        if forbidden:
            listed = output("unsquashfs", "-l", str(root_file)).splitlines()
            present = {line.split(" -> ", 1)[0].removeprefix("squashfs-root")
                       for line in listed if line.startswith("squashfs-root/")}
            conflicts = sorted(set(forbidden) & present)
            if conflicts:
                raise ValueError(f"rootfs contains retired conflicting files: {conflicts}")
        required_files = device_assets.resolve_required_files(data, tree=tree)
        paths = [item["path"].lstrip("/") for item in required_files]
        paths.append(data["build_tag_file"].lstrip("/"))
        extracted = temp / "root"
        subprocess.run(["unsquashfs", "-no-progress", "-d", str(extracted), str(root_file), *paths], check=True)
        extracted_root = extracted.resolve()
        extracted_paths = set(paths)
        for _ in range(4):
            extra_targets = []
            for rel in sorted(extracted_paths):
                candidate = extracted / rel
                if candidate.is_symlink() and not candidate.exists():
                    raw = os.readlink(candidate)
                    if raw.startswith("/"):
                        raise ValueError("required file resolves outside rootfs")
                    target = (candidate.parent / raw).resolve()
                    if not target.is_relative_to(extracted_root):
                        raise ValueError("required file resolves outside rootfs")
                    target_rel = target.relative_to(extracted_root).as_posix()
                    if target_rel not in extracted_paths:
                        extra_targets.append(target_rel)
            if not extra_targets:
                break
            subprocess.run(["unsquashfs", "-no-progress", "-f", "-d", str(extracted), str(root_file), *extra_targets], check=True)
            extracted_paths.update(extra_targets)
        for idx, item in enumerate(required_files):
            file = extracted / item["path"].lstrip("/")
            if not file.is_file() or file.stat().st_size == 0:
                raise ValueError(f"rootfs missing required file: {item['path']}")
            if not file.resolve().is_relative_to(extracted.resolve()):
                raise ValueError("required file resolves outside rootfs")
            if item.get("executable") and not file.stat().st_mode & 0o111:
                raise ValueError(f"rootfs file is not executable: {item['path']}")
            if item.get("elf_machine"):
                elf = file.read_bytes()[:20]
                if (len(elf) != 20 or elf[:6] != b"\x7fELF\x02\x01" or
                        int.from_bytes(elf[18:20], "little") != item["elf_machine"]):
                    raise ValueError(f"rootfs binary has wrong ELF architecture: {item['path']}")
            if item.get("source") and file.read_bytes() != (repo / item["source"]).read_bytes():
                raise ValueError(f"rootfs file differs from build source: {item['path']}")
            if item.get("build_source"):
                if tree is None or file.read_bytes() != (tree / item["build_source"]).read_bytes():
                    raise ValueError(f"rootfs file differs from adapted source: {item['path']}")
            if item.get("luci_view_entry"):
                menu_doc = json.loads(file.read_bytes())
                action = menu_doc.get(item["luci_view_entry"], {}).get("action", {})
                view_path = action.get("path")
                if (action.get("type") != "view" or not isinstance(view_path, str) or not view_path or
                        view_path.startswith("/") or ".." in Path(view_path).parts):
                    raise ValueError(f"invalid LuCI menu view entry in {item['path']}: {action}")
                view_rel = "www/luci-static/resources/view/" + view_path + ".js"
                view_root = temp / f"luci-view-{idx}"
                subprocess.run(["unsquashfs", "-no-progress", "-d", str(view_root), str(root_file), view_rel], check=True)
                view_file = view_root / view_rel
                if not view_file.is_file() or view_file.stat().st_size == 0:
                    raise ValueError(f"rootfs missing menu-selected LuCI view: /{view_rel}")
                if not view_file.resolve().is_relative_to(view_root.resolve()):
                    raise ValueError("menu-selected LuCI view resolves outside rootfs")
                if item.get("luci_view_build_root"):
                    expected_view = None if tree is None else tree / item["luci_view_build_root"] / (view_path + ".js")
                    if expected_view is None or not expected_view.is_file() or view_file.read_bytes() != expected_view.read_bytes():
                        raise ValueError(f"rootfs LuCI view differs from adapted source: /{view_rel}")
                paths.append(view_rel)
        tag = extracted / data["build_tag_file"].lstrip("/")
        if not tag.is_file() or tag.read_text().strip() != os.environ["WRT_RELEASE_TAG"]:
            raise ValueError("rootfs build tag differs from this build")
        report = {"dtb_compatible": compatible, "ubi_reg": data.get("ubi_reg"),
                  "verified_files": paths}
        if forbidden:
            report["verified_absent_files"] = forbidden
        (reports / "verified-payload.json").write_text(json.dumps(report, indent=2) + "\n")
