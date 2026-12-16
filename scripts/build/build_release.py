"""Build a complete RetroN SQ image without mounting any filesystem."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from prepare_release import (
    HERE,
    OVERLAY,
    REPO,
    audit_tree,
    install_binaries,
    install_root,
    install_userdata,
    inventory,
    put,
)
from sq_field import (
    HISTORY_RUNTIME_SHA, LEGACY_RUNTIME_SHA, LIBRARY_SHA, PINNED_RUNTIMES,
    RUNTIME_SHA, install_field, install_info,
    install_provisioner, reuse_runtime,
)
from release_image import (
    IMAGE_NAME,
    SIZE,
    STOCK,
    USERDATA_KIB,
    assemble,
    audit,
    digest,
    regular,
    require,
    verify_stock,
)


def run(*command, capture=False, cwd=None, env=None):
    print("+", " ".join(map(str, command)), flush=True)
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    ).stdout


def unpack_root(image, root):
    run("unsquashfs", "-no-progress", "-processors", "2", "-d", root, regular(image))


def unpack_user(image, directory):
    # debugfs can report a failed rdump with exit code zero.
    require(not any(c in str(directory) for c in '"\n\r\\'), "unsupported debugfs path")
    directory.mkdir()
    output = run("debugfs", "-R", f'rdump / "{directory}"', regular(image), capture=True)
    errors = [line for line in output.splitlines() if line and not line.startswith("debugfs ")]
    require(not errors, f"userdata extraction failed: {errors[:3]}")


def assert_roundtrip(before, after):
    actual = inventory(after)
    changed = [p for p in sorted(set(before) | set(actual)) if before.get(p) != actual.get(p)]
    require(not changed, f"filesystem round trip changed {len(changed)} entries: {changed[:6]}")


def check_workdir(work):
    # SquashFS has case-distinct Mali links and device nodes. Never stage on NTFS.
    lower = work / "case"
    upper = work / "CASE"
    lower.touch()
    upper.touch(exist_ok=False)
    require(not os.path.samefile(lower, upper), "staging requires case-sensitive storage")
    link = work / "link"
    link.symlink_to(lower.name)
    require(link.is_symlink() and link.samefile(lower), "staging requires Linux symlinks")
    kind = run("stat", "-f", "-c", "%T", work, capture=True).strip()
    require(
        kind in ("ext2/ext3", "ext4", "tmpfs", "overlayfs", "xfs", "btrfs"),
        f"use Linux storage for staging, got {kind}",
    )


def compiler_environment(tree, out):
    # fakeroot is needed to repack the console node, but breaks host configure
    # tests. Remove just its preload and IPC variables from compiler children.
    env = os.environ.copy()
    if env.pop("FAKEROOTKEY", None):
        env.pop("FAKED_MODE", None)
        libraries = env.pop("LD_PRELOAD", "").replace(":", " ").split()
        remaining = [lib for lib in libraries if not Path(lib).name.startswith("libfakeroot")]
        if remaining:
            env["LD_PRELOAD"] = ":".join(remaining)
    elif os.geteuid() == 0:
        raise ValueError(
            "Buildroot requires an ordinary user. Run the shell entry point without sudo."
        )
    env["PATH"] = os.pathsep.join(
        p for p in env["PATH"].split(os.pathsep) if p and not any(c.isspace() for c in p)
    )
    env["BR2_DL_DIR"] = str(out / "dl")
    env["BR2_CCACHE_DIR"] = str(out / "ccache")
    env["BR2_PRIMARY_SITE"] = (tree / "dl").as_uri()
    return env


def prepare_sdk_output(tree, destination):
    """Reconfigure only an empty folder or this checkout's own SDK output."""
    out = destination.resolve()
    require(
        out != tree and tree not in out.parents and out not in tree.parents,
        "use a separate out-of-tree Buildroot directory",
    )
    require(not destination.is_symlink(), "use the direct path to the SDK directory")
    require(
        not any(c.isspace() for c in str(out) + str(tree)),
        "Buildroot source and output paths cannot contain spaces",
    )
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        config = out / ".config"
        makefile = out / "Makefile"
        require(
            config.is_file()
            and makefile.is_file()
            and f'BR2_DEFCONFIG="{tree}/configs/retron_sq_defconfig"'
            in regular(config).read_text().splitlines()
            and f"MAKEARGS := -C {tree}" in regular(makefile).read_text().splitlines(),
            f"choose an empty directory or an existing RetroN SQ SDK output: {out}",
        )
    if sys.platform.startswith("linux"):
        with tempfile.TemporaryDirectory(prefix=".retron-check-", dir=out) as tmp:
            check_workdir(Path(tmp))
    return out


@contextmanager
def sdk_lock(out):
    """Only one build may configure and populate a reusable SDK output."""
    import fcntl

    fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f"another build is using {out}") from exc
        yield
    finally:
        os.close(fd)


def check_sdk_tools(env):
    # Fail before the expensive SDK configuration step. These include the
    # commands probed by buildroot/support/dependencies/dependencies.sh.
    required = (
        "which",
        "sed",
        "/usr/bin/file",
        "make",
        "gcc",
        "g++",
        "patch",
        "perl",
        "tar",
        "wget",
        "cpio",
        "python",
        "unzip",
        "rsync",
        "bc",
    )
    missing = [name for name in required if not shutil.which(name, path=env["PATH"])]
    require(not missing, "missing Buildroot host tools: " + ", ".join(missing))


def check_frontend_config(path):
    """Check the features actually detected by RetroArch's own configure script."""
    enabled = [
        "ALSA",
        "DRM",
        "DYNAMIC",
        "EGL",
        "FLOATHARD",
        "GBM",
        "KMS",
        "MENU",
        "OPENGLES",
        "THREADS",
        "UDEV",
    ]
    disabled = ["VULKAN", "WAYLAND", "X11"]
    values = {}
    for line in regular(path).read_text().splitlines():
        name, sep, value = line.partition("=")
        if sep:
            values.setdefault(name.strip(), []).append(value.strip())
    for feature in enabled + disabled:
        key = "HAVE_" + feature
        expected = "1" if feature in enabled else "0"
        require(values.get(key) == [expected], f"unexpected frontend setting: {key}")


def builds_frontend(args):
    return bool(getattr(args, "from_source", False) or getattr(args, "buildroot", None))


def source_build(args, work):
    if not builds_frontend(args):
        return None, args.cores
    require(not args.cores, "--from-source builds its own cores")
    tree = (args.buildroot or REPO / "buildroot").resolve()
    regular(tree / "configs/retron_sq_defconfig")
    destination = args.out_of_tree or work / "buildroot"
    env = compiler_environment(tree, destination.resolve())
    check_sdk_tools(env)
    out = prepare_sdk_output(tree, destination)
    with sdk_lock(out):
        compile_source(tree, out, work, env)
        # Other builds can reuse the cache once our own copy is complete.
        binary = regular(out / "target/usr/bin/retroarch")
        private = work / "frontend/usr/bin/retroarch"
        private.parent.mkdir(parents=True)
        shutil.copyfile(binary, private)
        require(digest(private) == digest(binary), "frontend copy changed")
    return work / "frontend", work / "cores"


def compile_source(tree, out, work, env):
    # Keep all writable Buildroot state on Linux. The repository can be
    # mounted read-only, including its pre-populated download directory.
    make = ("make", "-C", tree, f"O={out}", f"BR2_PRIMARY_SITE={(tree / 'dl').as_uri()}")
    run(*make, "retron_sq_defconfig", env=env)
    run("bash", REPO / "scripts/verify/check_buildroot_config.sh", out / ".config")
    run(*make, "retroarch", env=env)
    check_frontend_config(out / "build/retroarch-1.16.0/config.mk")
    run(
        "bash",
        HERE / "compile_retroarch_cores.sh",
        "--buildroot",
        tree,
        "--out-of-tree",
        out,
        "--output",
        work / "cores",
        env=env,
    )


# The stock runtime and the SQ 10 import remain available for comparison.
SQ_REVISION = "11"
SCANOUT_REVISION = "12"


def sq_revision(args):
    # Keep original SQ 02 runtime comparisons identifiable even with a renamed file.
    runtime = getattr(args, "runtime_sha256", None)
    if runtime == LEGACY_RUNTIME_SHA:
        return "05"
    if runtime == HISTORY_RUNTIME_SHA:
        return "09"
    if builds_frontend(args):
        return SCANOUT_REVISION
    return SQ_REVISION


def output_name(args):
    if getattr(args, "universal", False):
        name = f"RetroN-SQ-Universal-{sq_revision(args)}.img"
    elif getattr(args, "library_image", None):
        name = f"RetroN-SQ-Hardware-{sq_revision(args)}.img"
    elif getattr(args, "usb_ethernet", True):
        name = f"RetroN-SQ-Standard-{sq_revision(args)}.img"
    else:
        name = IMAGE_NAME
    return Path(name).stem + "-Ethernet.img" if getattr(args, "usb_ethernet", True) else name


def verify_sq_frontend(program, *, require_history=False, require_retry=False,
                       require_scanout=False):
    # Reusing an older SDK output can skip the patch and build stages.
    # Reject that frontend before packaging, including for a runtime import.
    binary = regular(program).read_bytes()
    require(
        b"[DRM]: SQ HDMI route:" in binary,
        "RetroArch is missing the SQ HDMI fix. Build from source with a fresh SDK output.",
    )
    if require_history or require_retry or require_scanout:
        require(
            b"[Menu]: SQ playlist Quick Menu queued." in binary,
            "RetroArch is missing the SQ History fix. Use a fresh SDK output.",
        )
    if require_retry or require_scanout:
        require(
            b"[DRM]: SQ HDMI retry: ready after " in binary,
            "RetroArch is missing the SQ HDMI retry. Use a fresh SDK output.",
        )
    if require_scanout:
        require(
            b"[KMS]: SQ front buffers released." in binary,
            "RetroArch is missing the SQ display buffer fix. Use a fresh SDK output.",
        )


def build(args, work, candidate):
    check_workdir(work)
    inputs = verify_stock(args.stock_root)
    run(
        "sh",
        REPO / "scripts/verify/validate_autoconfigs.sh",
        OVERLAY / "userdata/retroarch/autoconfig",
    )
    if args.runtime_image:
        require(not (args.from_source or args.buildroot or args.cores),
                "--runtime-image is a complete pinned frontend and core selection")
        frontend, cores = reuse_runtime(args.runtime_image, work, args.runtime_sha256)
    else:
        frontend, cores = source_build(args, work)
    if frontend:
        verify_sq_frontend(
            frontend / "usr/bin/retroarch",
            require_history=args.runtime_sha256 == HISTORY_RUNTIME_SHA,
            require_retry=args.runtime_sha256 == RUNTIME_SHA,
            require_scanout=builds_frontend(args),
        )
    root, user = work / "root", work / "user"
    unpack_root(inputs["rootfs"], root)
    unpack_user(inputs["userdata"], user)
    install_root(root)
    assets = install_userdata(user)
    if args.library_image and frontend:
        # The immutable rescue frontend is the stock binary that displayed
        # the menu on this console. Do not load it from the game partition.
        stock_frontend = regular(root / "usr/bin/retroarch")
        require(digest(stock_frontend) ==
                "12a26c01f078b18ad56f0ec6cd06b39e48cf16a276411ef2d0baa786812594ff",
                "unexpected stock fallback frontend")
        put(root / "usr/bin/sq-rescue", stock_frontend.read_bytes())
    install_binaries(root, frontend, cores)
    install_info(root / "usr/lib/libretro")
    if args.library_image:
        install_field(args.library_image, work, root, user, ethernet=args.usb_ethernet)
    flavor = "hardware" if args.library_image else "standard"
    if args.universal:
        require(args.library_image, "universal edition requires the offline library and SQ Check")
        install_provisioner(work, root, user)
        flavor = "universal"
    runtime = "1.16.0" if frontend else "1.7.4"
    from sq_ethernet import install_modules

    features = install_modules(work, root, user, inputs["boot"], args.usb_ethernet)
    label = " USB Ethernet" if args.usb_ethernet else ""
    label = f"SQ {flavor} {sq_revision(args)} RetroArch {runtime}{label}\n"
    put(root / "etc/sq-build", label.encode(), 0o644)
    before = audit_tree(root, user, assets)
    tree, data = inventory(root), inventory(user)

    sq, ud = work / "rootfs.sqsh", work / "userdata.ext2"
    run(
        "mksquashfs",
        root,
        sq,
        "-noappend",
        "-comp",
        "gzip",
        "-b",
        "128K",
        "-processors",
        "2",
        "-no-progress",
    )
    run(
        "mke2fs",
        "-q",
        "-t",
        "ext2",
        "-b",
        "1024",
        "-O",
        "^metadata_csum,^64bit",
        "-L",
        "userdata",
        "-d",
        user,
        ud,
        str(USERDATA_KIB),
    )
    run("e2fsck", "-fn", ud)

    # Prove both generated filesystems round trip, then compare their hashes to
    # the actual disk regions. No second SquashFS pack or mutable staging pass.
    packed_root, packed_user = work / "packed-root", work / "packed-user"
    unpack_root(sq, packed_root)
    unpack_user(ud, packed_user)
    assert_roundtrip(tree, packed_root)
    assert_roundtrip(data, packed_user)
    require(audit_tree(packed_root, packed_user, assets) == before, "ARM binaries changed")
    components = dict(inputs, rootfs=sq, userdata=ud)
    result = assemble(components, candidate)
    report = run("sgdisk", "-v", candidate, capture=True)
    require("No problems found" in report, f"GPT verification failed: {report[-500:]}")
    verify_stock(args.stock_root)
    return {
        "image": output_name(args),
        "sha256": result,
        "bytes": SIZE,
        "frontend": "buildroot" if frontend else "stock",
        "edition": flavor,
        "sq_revision": sq_revision(args),
        "clock_build_unix": int((packed_root / "etc/sq-build").stat().st_mtime),
        **features,
        "library_image_sha256": LIBRARY_SHA if args.library_image else None,
        "runtime_image_sha256": args.runtime_sha256,
        "boot_logo_sha256": digest(packed_root / "etc/sq-unleashed.png"),
        "stock_sha256": {name: item[2] for name, item in STOCK.items()},
        "components": {
            name: {"bytes": path.stat().st_size, "sha256": digest(path)}
            for name, path in components.items()
        },
        "stock_assets": assets,
        "arm_objects": before,
        "rootfs_entries": len(tree),
        "userdata_entries": len(data),
        "hardware_verified": False,
    }


def publish(args):
    args.runtime_sha256 = None
    if getattr(args, "runtime_image", None):
        args.runtime_sha256 = digest(regular(args.runtime_image))
        require(args.runtime_sha256 in PINNED_RUNTIMES,
                "use the pinned SQ 10 runtime or a verified SQ 06 or SQ 02 comparison image")
    output = args.release.resolve()
    output.mkdir(parents=True, exist_ok=True)
    final = output / output_name(args)
    names = [final.name + ".json", final.name + ".sha256", final.name]
    for name in names:
        require(
            not os.path.lexists(output / name),
            f"already exists, choose another --release: {output / name}",
        )
    require(
        sys.platform.startswith("linux") and os.geteuid() == 0,
        "use the Linux shell entry point with fakeroot or the build container",
    )
    with tempfile.TemporaryDirectory(
        prefix="retron-build-", dir=args.staging
    ) as workdir, tempfile.TemporaryDirectory(prefix=".retron-", dir=output) as delivery:
        staging = Path(delivery)
        candidate = staging / (final.name + ".partial")
        report = build(args, Path(workdir), candidate)
        require(audit(candidate) == report["sha256"], "final candidate changed")
        (staging / names[0]).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        (staging / names[1]).write_text(f"{report['sha256']}  {final.name}\n", encoding="ascii")
        # A same-filesystem link publishes atomically without replacing existing
        # output, even if a concurrent build wins between preflight and commit.
        installed = []
        try:
            for name in names:
                source = candidate if name == final.name else staging / name
                os.link(source, output / name)
                installed.append((source, output / name))
        except OSError:
            for source, path in installed:
                if path.samefile(source):
                    path.unlink()
            raise
    print(f"Verified {final} ({SIZE} bytes)\nSHA256 {report['sha256']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stock-root", type=Path, default=REPO, help="directory of verified stock inputs"
    )
    parser.add_argument(
        "-s", "--staging", type=Path, help="existing Linux parent for private staging"
    )
    parser.add_argument("-r", "--release", type=Path, help="fresh release directory")
    parser.add_argument("--cores", type=Path, help="explicit directory of additional ARM cores")
    parser.add_argument("--library-image", type=Path,
                        help="install offline data from the pinned v3.8.47 archive and SQ Check")
    parser.add_argument("--runtime-image", type=Path,
                        help="reuse just the frontend and four cores from our verified 1.16.0 image")
    parser.add_argument("--universal", action="store_true",
                        help="opt in to one-time expansion of an untouched compact SD layout")
    lan = parser.add_mutually_exclusive_group()
    lan.add_argument("--usb-ethernet", dest="usb_ethernet", action="store_true",
                     help="include front USB Ethernet drivers and IPv4 DHCP (default)")
    lan.add_argument("--no-usb-ethernet", dest="usb_ethernet", action="store_false",
                     help="omit USB Ethernet for a comparison build")
    parser.set_defaults(usb_ethernet=True)
    parser.add_argument(
        "--from-source", action="store_true", help="build the frontend and cores with Buildroot"
    )
    parser.add_argument(
        "-b", "--buildroot", type=Path, help="alternate Buildroot tree (implies --from-source)"
    )
    parser.add_argument(
        "-o", "--out-of-tree", type=Path, help="dedicated Linux Buildroot output/cache"
    )
    args = parser.parse_args()
    if args.release is None:
        args.release = REPO / "release_output"
        if args.usb_ethernet:
            args.release /= "usb-ethernet"
    if args.out_of_tree and not (args.from_source or args.buildroot):
        parser.error("--out-of-tree needs --from-source or --buildroot")
    os.environ["LC_ALL"] = "C"
    publish(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Build failed: {exc}")
