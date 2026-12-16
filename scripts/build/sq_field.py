"""Reproducible optional inputs for the SQ hardware build. No online fetches."""

import hashlib
import shutil
import subprocess

from prepare_release import REPO, overlay_text, put
from release_image import (
    SECTORS,
    PARTITIONS,
    STOCK,
    capacity,
    chunks,
    digest,
    layout,
    offset,
    regular,
    require,
    verify,
)

LIBRARY_SHA = "9dca9e668eebbae18ba71750d2399c3063e01455bb76661186f9dbe1a477e370"
ASSET_SET = "1c0707cd55b5f5d300f6267721ea34deac2a2aa7a2c9f48a91f04eeb20a68b89"
# Preserve the older cold-start and History builds for identified comparisons.
LEGACY_RUNTIME_SHA = "9209d15322b2269923765c70590398f7e8abf75d5d739e3e5dda09082ae1f297"
HISTORY_RUNTIME_SHA = "33db156532b3c2cf671bd70e656d718aa690b1a8ea24e2a972603ea482909c15"
RUNTIME_SHA = "9968f6e64c4bd59fd59abf6a7837b4d43d051cc958d9342faac550e1ed4b2b74"
PINNED_RUNTIMES = (RUNTIME_SHA, HISTORY_RUNTIME_SHA, LEGACY_RUNTIME_SHA)
RDB = {
    "Game Boy": "1e1ca72f875df1beca51cf5a193da1f5910b1bb82e3dbae3fecd91a1298f46c6",
    "Game Boy Color": "bbdddae218befd017fbd6dcfb82aea560adacae8010b272e78f22a406e42c6b0",
    "Game Boy Advance": "cbc1ff7dc506aed6ba4f3c3e55c601d79ea12601e2a84c5b8730bc3483376e60",
}

# Offer the systems supported by this image. Omit ambiguous raw BIN and disk
# formats requiring additional firmware, even where a core can accept them.
GB = "Nintendo - Game Boy"
GBC = GB + " Color"
GBA = GB + " Advance"
NES = "Nintendo - Nintendo Entertainment System"
SNES = "Nintendo - Super Nintendo Entertainment System"
CORE_INFO = {
    "gambatte": ("Gambatte", "GB / GBC", "gb|gbc|dmg", (GB, GBC)),
    "vbam": ("VBA-M", "GB / GBC / GBA", "gb|gbc|gba|dmg|cgb|sgb", (GB, GBC, GBA)),
    "mgba": ("mGBA", "GB / GBC / GBA", "gb|gbc|gba", (GB, GBC, GBA)),
    "gpsp": ("gpSP", "GBA", "gba", (GBA,)),
    "fceumm": ("FCEUmm", "NES", "nes|unf|unif", (NES,)),
    "snes9x2005": ("Snes9x 2005", "SNES", "sfc|smc|fig|swc", (SNES,)),
}


def install_info(lib):
    """RetroArch uses these local records for Load Content and core suggestions."""
    for key, (name, system, extensions, databases) in CORE_INFO.items():
        if not (lib / f"{key}_libretro.so").is_file():
            continue
        info = (
            f'display_name = "Nintendo - {system} ({name})"\n'
            f'corename = "{name}"\n'
            f'supported_extensions = "{extensions}"\n'
            f'database = "{"|".join(databases)}"\n'
            'categories = "Emulator"\n'
            'supports_no_game = "false"\n'
            "firmware_count = 0\n"
        )
        put(lib / f"{key}_libretro.info", info.encode(), 0o644)


def install_library(image, work, user):
    """Import data only from the preserved v3.8.47 build, never its boot scripts."""
    require(
        digest(regular(image)) == LIBRARY_SHA, "unexpected offline library source image"
    )
    part = work / "library.ext2"
    assets = work / "library"
    assets.mkdir()
    with image.open("rb") as src, part.open("xb") as dst:
        src.seek(offset("userdata"))
        for data in chunks(src, capacity("userdata")):
            dst.write(data)
    for cmd in (
        f'rdump /retroarch/database "{assets}"',
        f'rdump /retroarch/assets/rgui "{assets}"',
        f'dump /retroarch/assets/COPYING "{assets}/COPYING"',
    ):
        result = subprocess.run(
            ["debugfs", "-R", cmd, part], capture_output=True, check=True, text=True
        )
        require(
            not [s for s in result.stderr.splitlines() if not s.startswith("debugfs ")],
            "offline asset extraction failed",
        )
    manifest = hashlib.sha256()
    selected = []
    for path in sorted(assets.rglob("*")):
        require(not path.is_symlink(), "linked library entry")
        if path.is_dir():
            continue
        name = path.relative_to(assets).as_posix()
        checksum = digest(regular(path))
        manifest.update(f"{name} {checksum}\n".encode())
        if name.startswith("database/rdb/"):
            target = user / "retroarch" / name
        else:
            target = user / "retroarch/assets" / name
        selected.append((path, target))
    require(
        len(selected) == 135 and manifest.hexdigest() == ASSET_SET,
        "offline library drift",
    )
    for path, target in selected:
        require(not target.exists(), f"would overwrite {target}")
        put(target, path.read_bytes(), 0o644)
    for label, expected in RDB.items():
        path = user / "retroarch/database/rdb" / f"Nintendo - {label}.rdb"
        require(
            digest(path) == expected and path.read_bytes().startswith(b"RARCHDB\0"),
            f"invalid offline {label} database",
        )
    put(
        user / "retroarch/assets/SOURCE.txt",
        b"Libretro RetroArch RGUI assets, from the local RetroN SQ v3.8.47 archive.\n"
        b"See COPYING and the individual author credits in rgui/.\n"
        b"https://github.com/libretro/retroarch-assets\n",
        0o644,
    )


def reuse_runtime(image, work, expected=RUNTIME_SHA):
    """Extract only the pinned frontend and four cores, never the old overlay."""
    require(expected in PINNED_RUNTIMES, "unknown SQ runtime")
    verify(image, expected)
    source = work / "runtime"
    cores = work / "extra"
    names = [
        f"{core}_libretro.so" for core in ("gpsp", "fceumm", "snes9x2005", "gambatte")
    ]
    subprocess.run(
        [
            "unsquashfs",
            "-no-progress",
            "-processors",
            "2",
            "-o",
            str(offset("rootfs")),
            "-d",
            source,
            image,
            "usr/bin/retroarch",
            *["usr/lib/libretro/" + n for n in names],
        ],
        check=True,
    )
    cores.mkdir()
    for name in names:
        shutil.copyfile(regular(source / "usr/lib/libretro" / name), cores / name)
    return source, cores


def compile_arm(source, output, *flags):
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "arm-linux-gnueabihf-gcc",
            "-std=c11",
            "-Os",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-mcpu=cortex-a7",
            "-mfpu=neon-vfpv4",
            "-mfloat-abi=hard",
            "-s",
            *flags,
            "-o",
            output,
            REPO / "cfw/hardware" / source,
        ],
        check=True,
    )
    output.chmod(0o755)


def build_game(work):
    """Build the original ARM7TDMI test cartridge for the installed GBA cores."""
    elf = work / "path.elf"
    rom = work / "path.gba"
    subprocess.run(
        [
            "arm-linux-gnueabihf-gcc",
            "-mcpu=arm7tdmi",
            "-marm",
            "-mfloat-abi=soft",
            "-Werror",
            "-Wall",
            "-Wextra",
            "-Os",
            "-ffreestanding",
            "-fno-pic",
            "-fno-pie",
            "-no-pie",
            "-nostdlib",
            "-fno-unwind-tables",
            "-Wl,--build-id=none,--section-start=.entry=0x08000000,-Ttext=0x08000100",
            "-o",
            elf,
            REPO / "cfw/hardware/sq_path.c",
        ],
        check=True,
    )
    subprocess.run(
        ["arm-linux-gnueabihf-objcopy", "-O", "binary", elf, rom], check=True
    )
    data = bytearray(rom.read_bytes())
    require(
        256 <= len(data) <= 4096
        and data[:4] == b"\x2e\0\0\xea"
        and data[160:172] == b"SQ PATH     "
        and data[178] == 150
        and b"SRAM_V113" in data,
        "invalid SQ Path cartridge",
    )
    data[189] = (-sum(data[160:189]) - 25) & 255
    return bytes(data).ljust(4096, b"\0")


def install_field(image, work, root, user, *, ethernet=False):
    install_library(image, work, user)
    put(root / "usr/bin/sq-boot-copy", overlay_text("usr/bin/sq-boot-copy"))
    put(root / "usr/bin/sq-reader-watch", overlay_text("usr/bin/sq-reader-watch"))
    put(root / "etc/sq-boot.sha256", (STOCK["boot"][2] + "\n").encode("ascii"), 0o644)
    lib = root / "usr/lib/libretro"
    compile_arm(
        "sq_check.c", lib / "sqcheck_libretro.so", "-shared", "-fPIC", "-Wl,-z,defs",
        *(["-DSQ_USB_ETHERNET"] if ethernet else []),
    )
    put(
        lib / "sqcheck_libretro.info",
        (
            'display_name = "SQ Hardware Check"\ncorename = "SQ Check"\n'
            'supported_extensions = "sqtest"\nsupports_no_game = "false"\n'
            'categories = "Utility"\nfirmware_count = 0\n'
        ).encode(),
        0o644,
    )
    put(user / "rom/SQ Hardware Check.sqtest", b"SQ self-test v1\n", 0o644)
    put(user / "rom/SQ Path.gba", build_game(work), 0o644)


def layout_header(folder, game):
    """Generate the exact compact GPTs from the same source as the PC installer."""
    first, last, _ = layout()
    text = (
        f"#define COMPACT_SECTORS {SECTORS}u\n#define START {PARTITIONS['ROMS'][0]}u\n"
    )
    require(len(game) == 4096, "SQ Path must fit one cluster")
    for name, data in (("compact", first), ("compact_backup", last), ("sq_path", game)):
        text += f"static const unsigned char {name}[{len(data)}] = {{\n"
        text += "".join(f"    [{i}]={b},\n" for i, b in enumerate(data) if b)
        text += "};\n"
    put(folder / "sq_layout.h", text.encode(), 0o644)


def install_provisioner(work, root, user):
    layout_header(work, (user / "rom/SQ Path.gba").read_bytes())
    compile_arm("sq_provision.c", root / "usr/bin/sq-provision", "-I", work, "-static")
    put(user / ".sq-new", b"RetroN SQ universal 01\n", 0o600)
