"""Build the SQ's opt-in diagnostics service from a pinned offline source."""
import os
import subprocess

from prepare_release import REPO, put
from release_image import digest, regular, require
from sq_field import compile_arm

VERSION = "2026.95"
SOURCE = REPO / f"buildroot/dl/dropbear-{VERSION}.tar.bz2"
SHA = "931b8ed5e8f5493951af656bf0e52164e7cc49a073f8942fabb580472680ad36"
USER_ID = 727


def build_dropbear(work, dest, root):
    require(digest(regular(SOURCE)) == SHA, "wrong Dropbear source, see docs/SQ-ETHERNET.md")
    folder = work / "dropbear"
    folder.mkdir()
    # The cross SDK defaults even 32-bit fcntl to GLIBC_2.28. Link against
    # the real stock libraries. The linker's development files stay in the SDK.
    link = work / "sq-lib"
    link.mkdir()
    for name in ("libc", "libutil", "ld"):
        (link / (name + "-2.26.so")).symlink_to(regular(root / "lib" / (name + "-2.26.so")))
    (link / "libutil.so").symlink_to("libutil-2.26.so")
    (link / "libc.so").write_text(
        "GROUP ( libc-2.26.so libc_nonshared.a AS_NEEDED ( ld-2.26.so ) )\n")
    env = dict(os.environ, CC="arm-linux-gnueabihf-gcc", CFLAGS="-Os -fstack-protector-strong",
               LDFLAGS=f"-L{link} -Wl,-z,relro,-z,now", LC_ALL="C")
    for name in ("MAKEFLAGS", "MFLAGS", "CONFIG_SITE", "CPPFLAGS", "LD", "AR"):
        env.pop(name, None)

    def run(*command):
        output = subprocess.run(command, cwd=folder, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        require(output.returncode == 0, f"Dropbear {command[0]} failed\n{output.stdout[-2000:]}")

    run("tar", "-xjf", SOURCE, "--strip-components=1", "--no-same-owner")
    settings = regular(REPO / "cfw/ethernet/dropbear-options.h")
    (folder / "localoptions.h").write_bytes(settings.read_bytes())
    # These tools open small RAM files. Large-file fcntl64 needs glibc
    # 2.28 on armhf, whereas the verified SQ root provides 2.26.
    run("./configure", "--host=arm-linux-gnueabihf", "--disable-zlib", "--disable-largefile",
        "--disable-lastlog", "--disable-utmp", "--disable-utmpx", "--disable-wtmp",
        "--disable-wtmpx", "--disable-loginfunc", "--disable-syslog", "--disable-shadow",
        "--enable-bundled-libtom")
    run("make", "-j4", "PROGRAMS=dropbear dropbearkey")
    for name in ("dropbear", "dropbearkey"):
        run("arm-linux-gnueabihf-strip", name)
        put(dest / name, regular(folder / name).read_bytes())
    put(dest / "LICENSE.dropbear", regular(folder / "LICENSE").read_bytes(), 0o644)
    return {"version": VERSION, "source_sha256": SHA, "options_sha256": digest(settings),
            "server_sha256": digest(dest / "dropbear"), "default": "off", "port": 2222}


def install_bench(work, root, dest):
    query = "/usr/lib/sq-ethernet/bench-query"
    for name, entry in (
        ("passwd", f"sqbench:x:{USER_ID}:{USER_ID}:SQ diagnostics:/run/sq-ssh:{query}"),
        ("group", f"sqbench:x:{USER_ID}:"),
    ):
        path = regular(root / "etc" / name)
        data = path.read_text()
        for row in data.splitlines():
            parts = row.split(":")
            require(len(parts) >= 3 and parts[0] != "sqbench" and parts[2] != str(USER_ID),
                    f"unexpected SQ account in {name}")
        put(path, (data.rstrip("\n") + "\n" + entry + "\n").encode(), 0o644)
    path = regular(root / "etc/shells")
    put(path, (path.read_text().rstrip("\n") + "\n" + query + "\n").encode(), 0o644)
    for name in ("bench-start", "bench-snapshot", "bench-query"):
        source = regular(REPO / f"cfw/ethernet/{name}.sh")
        data = source.read_bytes()
        require(data.startswith(b"#!/bin/sh\n") and b"\r" not in data, "invalid " + name)
        subprocess.run(["sh", "-n", source], check=True)
        put(dest / name, data)
    compile_arm("sq_serve.c", dest / "serve")
    return build_dropbear(work, dest, root)
