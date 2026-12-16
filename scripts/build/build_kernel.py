"""Build the experimental RK3128 kernel in a private, case-sensitive directory."""

import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from release_image import ROOT_GUID, capacity, digest, regular, require

REPO = Path(__file__).resolve().parents[2]
NAME = "rk3128-brk01-experimental.img"
FRAGMENT = REPO / "buildroot/board/rockchip/rk3128/kernel_low_mem.config"


def overlay_edits(repo, tree, paths):
    """Apply tracked working edits to the archive, never to the user's checkout."""
    for path in paths:
        relative = Path(path).relative_to("kernel")
        require(relative.parts and ".." not in relative.parts, f"invalid kernel edit: {path}")
        src, dst = repo / path, tree / relative
        require(dst.resolve() == dst and src.resolve() == src, f"unexpected linked edit: {path}")
        if not src.exists():
            if dst.exists():
                regular(dst).unlink()
            continue
        data = regular(src).read_bytes()
        if b"\0" not in data:
            data = data.replace(b"\r\n", b"\n")
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        if data.startswith(b"#!"):
            dst.chmod(0o755)


def snapshot(tree, revision, changes):
    require(re.fullmatch("[a-f0-9]{40,64}", revision), "expected a kernel tree object ID")
    tree.mkdir()
    # Archive only the tracked tree. Ignore local object files, old images,
    # auto-generated headers and .config. Preserve Git modes and link targets.
    # Git 2.25 in the SDK ignores command-line safe.directory for a bind
    # mount owned by another UID. Limit the exception to this build's private
    # Git configuration and this exact checkout. Leave the user's HOME alone.
    profile = tree.parent / "git-profile"
    profile.mkdir(mode=0o700)
    config = profile / ".gitconfig"
    env = dict(
        os.environ,
        HOME=str(profile),
        XDG_CONFIG_HOME=str(profile / ".config"),
        GIT_CONFIG_GLOBAL=str(config),
    )
    subprocess.run(
        ["git", "config", "--file", config, "safe.directory", REPO],
        cwd=profile,
        env=env,
        check=True,
    )
    git = ["git", "-C", REPO]
    actual = subprocess.check_output([*git, "rev-parse", "HEAD:kernel"], text=True, env=env).strip()
    require(actual == revision, "kernel revision changed since preflight")
    # One historical Git entry has symlink mode but the full 22 KiB header
    # as its link text. Repair it only if the blob equals its intended target.
    binding = "include/dt-bindings/input/linux-event-codes.h"
    header = "include/uapi/linux/input-event-codes.h"
    objects = subprocess.check_output(
        [*git, "rev-parse", f"{revision}:{binding}", f"{revision}:{header}"], text=True, env=env
    ).splitlines()
    repair = len(objects) == 2 and objects[0] == objects[1]
    extract = ["tar", "-xf", "-", "-C", tree]
    if repair:
        extract.append(f"--exclude={binding}")
    with subprocess.Popen(
        [*git, "archive", "--format=tar", revision], stdout=subprocess.PIPE, env=env
    ) as stream:
        subprocess.run(extract, stdin=stream.stdout, check=True)
        require(stream.wait() == 0, "Git could not archive the kernel tree")
    if repair:
        (tree / binding).symlink_to("../../uapi/linux/input-event-codes.h")
    require(
        (tree / binding).resolve() == regular(tree / header), "incorrect input-event header link"
    )
    overlay_edits(REPO, tree, changes)


def check_resources(data, board):
    """Check the SDK's 512-byte resource index and its compiled board DTB."""
    require(
        len(data) >= 512 and data[:11] == b"RSCE\0\0\0\0\x01\x01\x01",
        "invalid Rockchip resource header",
    )
    count = struct.unpack_from("<I", data, 12)[0]
    require(0 < count < len(data) // 512, "invalid resource index size")
    resources = {}
    end = (count + 1) * 512
    for index in range(1, count + 1):
        tag, path, block, length = struct.unpack_from("<4s256sII", data, index * 512)
        name = path.split(b"\0", 1)[0]
        start = block * 512
        require(
            tag == b"ENTR"
            and name
            and name not in resources
            and start >= end
            and length
            and start + length <= len(data),
            "bad or overlapping resource entry",
        )
        end = start + length
        resources[name] = data[start:end]
    require(
        resources.get(b"rk-kernel.dtb") == board
        and board.startswith(b"\xd0\x0d\xfe\xed")
        and b"rockchip,rk3128-gamesim\0" in board
        and f"root=PARTUUID={ROOT_GUID} ".encode() in board,
        "missing or mismatched RK3128 board device tree or root PARTUUID",
    )


def check_image(path, tree):
    require(2048 <= regular(path).stat().st_size <= capacity("boot"), "invalid boot image size")
    data = path.read_bytes()
    require(
        2048 <= len(data) <= capacity("boot") and data.startswith(b"ANDROID!"),
        "invalid or oversized experimental boot image",
    )
    kernel, _, ramdisk, _, second, _, _, page = struct.unpack_from("<8I", data, 8)
    require(
        page in (2048, 4096) and not ramdisk and kernel and second, "unexpected Android boot header"
    )
    offset = page + (kernel + page - 1) // page * page
    require(
        offset + (second + page - 1) // page * page == len(data)
        and not any(data[page + kernel : offset])
        and not any(data[offset + second :]),
        "incorrect boot image padding or length",
    )
    compressed = data[page : page + kernel]
    resources = data[offset : offset + second]
    require(
        compressed[36:40] == b"\x18\x28\x6f\x01"
        and compressed == regular(tree / "arch/arm/boot/zImage").read_bytes(),
        "compressed kernel payload mismatch",
    )
    require(
        resources == regular(tree / "resource.img").read_bytes(),
        "device tree resource payload mismatch",
    )
    check_resources(resources, regular(tree / "arch/arm/boot/dts/rk3128-brk01.dtb").read_bytes())
    # Android v0's embedded image ID includes each little-endian payload size.
    image_id = hashlib.sha1()
    for payload in (compressed, b"", resources):
        image_id.update(payload)
        image_id.update(struct.pack("<I", len(payload)))
    require(data[576:596] == image_id.digest(), "incorrect Android boot image ID")


def compile_kernel(tree, args):
    env = dict(
        os.environ,
        ARCH="arm",
        CROSS_COMPILE=args.cross_compile,
        LC_ALL="C",
        KBUILD_BUILD_USER="builder",
        KBUILD_BUILD_HOST="retron",
        PYTHONDONTWRITEBYTECODE="1",
    )
    for key in ("KBUILD_OUTPUT", "KCONFIG_CONFIG", "MAKEFLAGS", "MFLAGS"):
        env.pop(key, None)
    tools = tree.parent / "bin"
    tools.mkdir(exist_ok=True)
    if not (tools / "python").exists():
        (tools / "python").symlink_to(sys.executable)
    env["PATH"] = ":".join([str(tools), *(p for p in env["PATH"].split(":") if p and " " not in p)])
    require(shutil.which(args.cross_compile + "gcc", path=env["PATH"]), "missing ARM compiler")

    def run(*cmd):
        subprocess.run(cmd, cwd=tree, env=env, check=True)

    run(
        "sh",
        "scripts/kconfig/merge_config.sh",
        "-m",
        "arch/arm/configs/rk3128_brk01_defconfig",
        FRAGMENT,
    )
    make = ["make", f"-j{args.jobs}", "HOSTCFLAGS=-O2 -std=gnu89 -fcommon"]
    run(*make, "olddefconfig")
    run("bash", REPO / "scripts/verify/check_kernel_config.sh", tree / ".config")
    if args.config_only:
        return
    run(*make, "rk3128-brk01.img")
    # The .img make target actually writes boot.img and zboot.img.
    # Only the zImage variant is appropriate for the 8 MiB test budget.
    candidate = tree / "zboot.img"
    check_image(candidate, tree)
    publish(candidate, args.release)


def publish(candidate, release):
    final = release / NAME
    checksum = digest(candidate)
    with tempfile.TemporaryDirectory(dir=release, prefix=".kernel-") as tmp:
        temp = Path(tmp) / NAME
        shutil.copyfile(candidate, temp)
        require(digest(temp) == checksum, "experimental image copy changed")
        sidecar = Path(str(temp) + ".sha256")
        sidecar.write_text(f"{checksum}  {NAME}\n", encoding="ascii")
        output_hash = release / sidecar.name
        os.link(sidecar, output_hash)
        try:
            os.link(temp, final)
        except OSError:
            if output_hash.samefile(sidecar):
                output_hash.unlink()
            raise
    print(f"Experimental kernel only. Hardware unverified. {final} SHA256 {checksum}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--cross-compile", default="arm-linux-gnueabihf-")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--config-only", action="store_true")
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--changed", nargs="*", default=[])
    args = parser.parse_args()
    require(1 <= args.jobs <= 64, "expected 1 to 64 jobs")
    if not args.config_only:
        args.release.mkdir(parents=True, exist_ok=True)
        for filename in (NAME, NAME + ".sha256"):
            require(not os.path.lexists(args.release / filename), f"already exists: {filename}")
    with tempfile.TemporaryDirectory(prefix="retron-kernel-") as directory:
        tree = Path(directory) / "kernel"
        snapshot(tree, args.tree, args.changed)
        compile_kernel(tree, args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Kernel build failed: {exc}")
