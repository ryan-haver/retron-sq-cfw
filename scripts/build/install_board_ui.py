"""Post-build hook for the separate legacy RK3128 board target only."""

import os
import subprocess
import sys
from pathlib import Path

from prepare_release import HERE, install_ui, put
from release_image import regular, require


def install_board(target):
    root = Path(target).absolute()
    out = Path(os.environ["BASE_DIR"]).resolve()
    config = regular(os.environ["BR2_CONFIG"]).read_text(encoding="utf-8")
    require(
        root == out / "target" == root.resolve() == Path(os.environ["TARGET_DIR"]),
        "expected the current Buildroot target directory",
    )
    require(
        'BR2_ROOTFS_POST_SCRIPT_ARGS="--retron-sq"' in config.splitlines()
        and any(
            line.startswith("BR2_ROOTFS_OVERLAY=") and "board/rockchip/rk3128/fs-overlay/" in line
            for line in config.splitlines()
        ),
        "expected the RetroN SQ legacy board configuration",
    )
    regular(root / "etc/inittab")
    # The main build uses pristine stock inputs. This separate target comes
    # from the SDK and may contain directory links into a host checkout.
    for path in (
        "etc/init.d",
        "etc/default",
        "etc/usbmount/mount.d",
        "etc/usbmount/umount.d",
        "usr/bin",
        "usr/share/usbmount",
        "etc/udev/rules.d",
        "lib/udev/rules.d",
        "userdata",
        "mnt/sdcard",
        "media/usb0",
        "run",
        "tmp",
    ):
        require((root / path).resolve() == root / path, f"unexpected linked board path: {path}")
    for path in ("userdata", "mnt/sdcard", "media/usb0", "run", "tmp"):
        (root / path).mkdir(parents=True, exist_ok=True)
    install_ui(root, stock=False)
    # Extensionless hooks in existing Windows checkouts may still have CRLF
    # and lack the executable bit. Repair only the target copies.
    hooks = root / "etc/init.d"
    for path in [hooks / "rcK", *hooks.glob("S??*")]:
        if path.is_symlink() or not path.is_file():
            continue
        data = path.read_bytes()
        if data.startswith(b"#!"):
            put(path, data.replace(b"\r\n", b"\n"))
    for name in ("etc/inittab", "etc/input-event-daemon.conf"):
        path = regular(root / name)
        put(path, path.read_bytes().replace(b"\r\n", b"\n"), 0o644)
    subprocess.run(["sh", HERE / "remediate_boot_issues.sh", root], check=True)


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 2, "expected Buildroot TARGET_DIR")
        install_board(sys.argv[1])
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Board UI installation failed: {exc}")
