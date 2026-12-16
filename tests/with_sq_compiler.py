"""Run one SQ test with the SDK's Linaro compiler on x86-64 Linux.

Use this only in a trusted SDK checkout. Windows Git can store the target
library symlinks as plain text. Recreate the required names in a private
temporary sysroot, without rewriting the checkout or installing a compiler.
"""
import argparse
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TARGET = "arm-linux-gnueabihf"
SDK = ROOT / "prebuilts/gcc/linux-x86/arm" / ("gcc-linaro-6.3.1-2017.05-x86_64_" + TARGET)
TESTS = {
    "arm": "tests/smoke_arm.py",
    "input": "controller/tests/smoke_input.py",
    "snes": "tests/test_sq_snes_memory.py",
}


def resolve_library(path, root):
    """Return a real target or the text of a small GNU ld script."""
    for _ in range(6):
        if path.parent not in (root / "lib", root / "usr/lib") or path.parent.resolve() != path.parent:
            raise ValueError("unexpected library directory")
        if path.is_symlink():
            dest = os.readlink(path)
        else:
            if not path.is_file():
                raise ValueError(f"missing target library: {path.name}")
            with path.open("rb") as f:
                data = f.read(512)
            if data.startswith((b"\x7fELF", b"!<arch>\n")):
                return path
            if data.startswith(b"/* GNU ld script") and path.stat().st_size < 512:
                # GNU ld interprets /lib relative to its sysroot only when
                # the linker script itself is inside that root.
                return data.replace(b"\r\n", b"\n")
            if path.stat().st_size >= 512:
                raise ValueError(f"unrecognized library: {path.name}")
            dest = data.decode("ascii").strip()
        if not re.fullmatch(r"(?:\.\./\.\./lib/)?[A-Za-z0-9_+.-]+\.so(?:\.[0-9.]+)?", dest):
            raise ValueError(f"unexpected library alias: {path.name}")
        path = Path(os.path.normpath(path.parent / dest))
    raise ValueError("target library alias loop")


def setup(work, sdk):
    """Expose the target headers and linked libraries only to this test."""
    libc = (sdk / TARGET / "libc").resolve(strict=True)
    root = work / "target"
    for folder in ("lib", "usr/lib"):
        view = root / folder
        view.mkdir(parents=True)
        for path in (libc / folder).iterdir():
            if path.is_dir() or not re.search(r"\.(?:a|o|so(?:\.[0-9.]+)?)$", path.name):
                continue
            entry = view / path.name
            src = resolve_library(path, libc)
            if isinstance(src, bytes):
                entry.write_bytes(src)
            else:
                entry.symlink_to(src)
    (root / "usr/include").symlink_to(libc / "usr/include", target_is_directory=True)
    bindir = work / "bin"
    bindir.mkdir()
    launcher = bindir / (TARGET + "-gcc")
    cc = sdk / "bin" / launcher.name
    # None of the test hosts use LTO. The plugin name is another text
    # link in a Windows checkout. Avoid loading it during these links.
    command = shlex.join([str(cc), "--sysroot=" + str(root), "-fno-use-linker-plugin"])
    launcher.write_bytes(('#!/bin/sh\nexec ' + command + ' "$@"\n').encode())
    launcher.chmod(0o700)
    return launcher, root


def probe(work, cc, root, qemu):
    if subprocess.check_output([cc, "-dumpmachine"], text=True).strip() != TARGET:
        raise ValueError("wrong SDK target")
    for mode in ("static", "dynamic"):
        exe = work / mode
        cmd = [cc, "-Wall", "-Werror", "-mcpu=cortex-a7", "-x", "c", "-", "-lm",
               "-lpthread", "-o", exe]
        if mode == "static":
            cmd.append("-static")
        source = (b'#include <stdio.h>\n#ifndef __ARM_PCS_VFP\n#error expected hard float\n#endif\n'
                  b'int main(void) { return puts("SQ ARM") < 0; }\n')
        subprocess.run(cmd, input=source, check=True, timeout=30)
        output = subprocess.check_output([qemu, "-cpu", "cortex-a7", "-L", root, exe], timeout=15)
        if output != b"SQ ARM\n":
            raise ValueError("ARM runtime probe failed")
        print("Verified Cortex-A7", mode, "test executable", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("test", choices=["probe", *TESTS])
    parser.add_argument("args", nargs=argparse.REMAINDER, help="arguments for the chosen Python test")
    args = parser.parse_args()
    if sys.platform != "linux" or platform.machine() != "x86_64":
        parser.error("the checked-in compiler runs on x86-64 Linux")
    qemu = shutil.which("qemu-arm")
    if not qemu:
        parser.error("qemu-arm is required")
    with tempfile.TemporaryDirectory(prefix="sq-compiler-") as tmp:
        work = Path(tmp)
        cc, root = setup(work, SDK)
        probe(work, cc, root, qemu)
        if args.test == "probe":
            return 0
        env = dict(os.environ, PATH=str(cc.parent) + os.pathsep + os.environ["PATH"])
        return subprocess.call([sys.executable, "-IB", ROOT / TESTS[args.test], *args.args], env=env)


if __name__ == "__main__":
    sys.exit(main())
