"""Build four small, original display and battery tests for the SQ system card."""

import argparse
import hashlib
from pathlib import Path
import struct


# Five bits per scanline, most significant pixel first.
GLYPHS = {
    "A": (14, 17, 17, 31, 17, 17, 17), "B": (30, 17, 17, 30, 17, 17, 30),
    "C": (15, 16, 16, 16, 16, 16, 15), "D": (30, 17, 17, 17, 17, 17, 30),
    "E": (31, 16, 16, 30, 16, 16, 31), "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (15, 16, 16, 23, 17, 17, 15), "I": (31, 4, 4, 4, 4, 4, 31),
    "N": (17, 25, 25, 21, 19, 19, 17), "Q": (14, 17, 17, 17, 21, 18, 13),
    "R": (30, 17, 17, 30, 20, 18, 17), "S": (15, 16, 16, 14, 1, 1, 30),
    "T": (31, 4, 4, 4, 4, 4, 4), "V": (17, 17, 17, 17, 17, 10, 4),
}
SYSTEMS = {
    "GB": ("gb", "gambatte", 0x42),
    "GBC": ("gbc", "gambatte", 0x43),
    "NES": ("nes", "fceumm", 0x4e),
    "SNES": ("sfc", "snes9x2005", 0x53),
}
PALETTE = struct.pack("<4H", 0x1841, 0x5771, 0x7fff, 0x26ff)


def panel(label, saved):
    """Draw both boot states on the native pixel grid with a generous TV margin."""
    width, height = (160, 144) if label.startswith("GB") else (256, 240 if label == "NES" else 224)
    screen = [bytearray(width) for _ in range(height)]

    def rect(x, y, w, h, ink):
        assert 0 <= x < x + w <= width and 0 <= y < y + h <= height
        for line in screen[y:y+h]:
            line[x:x+w] = bytes([ink]) * w

    def word(text, y, scale, ink):
        left = (width - (len(text)*6 - 1)*scale) // 2
        for letter in text:
            for row, mask in enumerate(GLYPHS[letter]):
                for x in range(5):
                    if mask & (16 >> x):
                        rect(left + x*scale, y + row*scale, scale, scale, ink)
            left += 6*scale

    top = height // 2 - 60
    mid = width // 2
    word("SQ", top, 2, 1)
    for x in (mid-64, mid+23):
        rect(x, top+6, 41, 2, 1)
    word(label, top+33, 6 if width == 160 else 8, 2)
    y = top+94
    rect(mid-40, y, 80, 26, 1 if saved else 3)
    word("SAVED" if saved else "FIRST", y+6, 2, 0)
    return screen


def artwork(label):
    return tile_maps(label, (panel(label, saved) for saved in (False, True)))


def tile_maps(label, screens):
    """Deduplicate 2-bit tiles across all the supplied screens."""
    ids = {bytes(16): 0}
    maps = []
    for screen in screens:
        table = bytearray(1024)
        for y in range(0, len(screen), 8):
            for x in range(0, len(screen[0]), 8):
                tile = bytes(sum(((pixel >> plane) & 1) << (7-i)
                                 for i, pixel in enumerate(line[x:x+8]))
                             for line in screen[y:y+8] for plane in (0, 1))
                if label == "NES":
                    tile = tile[::2] + tile[1::2]
                table[(y//8)*32 + x//8] = ids.setdefault(tile, len(ids))
        if label == "SNES":
            words = bytearray(2048)
            words[::2] = table
            table = words
        maps.append(table)
    assert len(ids) <= 256
    return b"".join(ids), b"".join(maps)


def little(value):
    return struct.pack("<H", value)


def game_boy(label, tag, tiles, maps, *, loop=None):
    # By default all three programs idle after drawing the panel. An optional
    # input loop receives the ROM and CPU address of its first instruction.
    # MBC1 with 8 KiB battery RAM. No boot ROM, third-party graphics or logo.
    rom = bytearray(32768)
    rom[0x100:0x104] = bytes.fromhex("00 c3 50 01")
    rom[0x134:0x13a] = b"SQTEST"
    rom[0x143] = 0xc0 if label == "GBC" else 0
    rom[0x147:0x14a] = bytes((3, 0, 2))
    rom[0x1000:0x1000+len(tiles)] = tiles
    rom[0x2000:0x2800] = maps
    rom[0x2800:0x2808] = PALETTE
    # Disable LCD during vertical blank if the emulator started it enabled.
    code = bytearray.fromhex("f3 f0 40 87 30 06 f0 44 fe 90 38 fa af e0 40 e0 42 e0 43")
    code += bytes.fromhex("3e 87 e0 47")
    if label == "GBC":
        code += bytes.fromhex("3e 80 e0 68 21 00 28 06 08 2a e0 69 05 20 fa")
    # Copy the shared tiles, then choose the map using the previous save tag.
    copy = bytes.fromhex("2a 12 13 0b 78 b1 20 f8")
    code += bytes.fromhex("21 00 10 11 00 80 01") + little(len(tiles)) + copy
    code += bytes.fromhex("3e 0a ea 00 00 21 00 20 06 01 fa 00 a0 fe") + bytes([tag])
    code += bytes.fromhex("20 03 26 24 04 3e") + bytes([tag])
    code += bytes.fromhex("ea 00 a0 78 ea 01 a0 11 00 98 01 00 04") + copy
    code += bytes.fromhex("3e 91 e0 40")
    code += loop(rom, 0x150 + len(code)) if loop else b"\x18\xfe"
    assert 0x150 + len(code) <= 0x1000
    rom[0x150:0x150+len(code)] = code
    rom[0x14d] = (-sum(rom[0x134:0x14d]) - 25) & 255
    rom[0x14e:0x150] = (sum(rom) & 65535).to_bytes(2, "big")
    return bytes(rom)


def nrom(tag, tiles, maps, *, loop=None):
    # One PRG and one CHR bank. Rendering stays off until two vertical blanks
    # have passed and the selected nametable and background palette are ready.
    prg = bytearray(16384)
    prg[0x1000:0x1800] = maps
    prg[0x1800:0x1804] = bytes.fromhex("0f 2a 30 28")
    blank = bytes.fromhex("2c 02 20 10 fb")
    code = bytearray.fromhex("78 d8 a2 ff 9a e8 8e 00 20 8e 01 20 2c 02 20")
    code += blank * 2
    code += bytes.fromhex("a9 3f 8d 06 20 a9 00 8d 06 20 a2 00 bd 00 98 8d 07 20 e8 e0 04 d0 f5")
    code += bytes.fromhex("a9 20 8d 06 20 a9 00 8d 06 20 85 00 a2 90 a0 01 ad 00 60 c9")
    code += bytes([tag]) + bytes.fromhex("d0 03 a2 94 c8 86 01 8c 01 60 a9") + bytes([tag])
    code += bytes.fromhex("8d 00 60 a2 04 a0 00 b1 00 8d 07 20 c8 d0 f8 e6 01 ca d0 f3")
    code += blank + bytes.fromhex("a9 00 8d 05 20 8d 05 20 a9 0a 8d 01 20")
    pc = 0x8000 + len(code)
    code += loop(prg, pc) if loop else b"\x4c" + little(pc)
    assert len(code) <= 0x1000
    prg[:len(code)] = code
    prg[-6:] = little(0x8000)*3
    return b"NES\x1a\x01\x01\x02\x00\x01".ljust(16, b"\0") + prg + tiles.ljust(8192, b"\0")


def lorom(tag, tiles, maps, *, loop=None, size_code=5):
    # Mode 0, background 1. DMA copies character and map words during blanking.
    assert size_code in (5, 7)
    rom = bytearray(1024 << size_code)
    rom[0x1000:0x1000+len(tiles)] = tiles
    rom[0x2000:0x3000] = maps
    rom[0x3000:0x3008] = PALETTE
    code = bytearray.fromhex("78 d8 18 fb e2 30 a9 80 8d 00 21 8d 15 21")
    code += bytes.fromhex("9c 00 42 9c 05 21 9c 0b 21 9c 0d 21 9c 0d 21")
    # The PPU starts on line one. Offset by one for a centered 224-line view.
    code += bytes.fromhex("a9 ff 8d 0e 21 8d 0e 21")
    code += bytes.fromhex("a9 10 8d 07 21 9c 21 21 a2 00 bd 00 b0 8d 22 21 e8 e0 08 d0 f5")
    code += bytes.fromhex("a9 01 8d 00 43 a9 18 8d 01 43 9c 04 43 9c 02 43")

    def dma(dest, count):
        return (bytes.fromhex("c2 20 a9") + little(dest) + bytes.fromhex("8d 16 21 a9")
                + little(count) + bytes.fromhex("8d 05 43 e2 20 a9 01 8d 0b 42"))

    code += bytes.fromhex("a9 90 8d 03 43") + dma(0, len(tiles))
    code += bytes.fromhex("a2 a0 a0 01 af 00 00 70 c9") + bytes([tag])
    code += bytes.fromhex("d0 03 a2 a8 c8 98 8f 01 00 70 a9") + bytes([tag])
    code += bytes.fromhex("8f 00 00 70 9c 02 43 8e 03 43") + dma(0x1000, 2048)
    code += bytes.fromhex("a9 01 8d 2c 21 a9 0f 8d 00 21")
    code += loop(rom, 0x8000 + len(code)) if loop else b"\x80\xfe"
    assert len(code) <= 0x1000
    rom[:len(code)] = code
    rom[0x7fc0:0x7fd5] = b"SQ TEST".ljust(21)
    rom[0x7fd5:0x7fe0] = bytes.fromhex("20 02 05 03 01 01 00 ff ff 00 00")
    rom[0x7fd7] = size_code
    rom[0x7ffa:0x8000] = little(0x8000)*3
    checksum = sum(rom) & 65535
    rom[0x7fdc:0x7fe0] = little(checksum ^ 65535) + little(checksum)
    return bytes(rom)


def patterns():
    for label, (suffix, core, tag) in SYSTEMS.items():
        tiles, maps = artwork(label)
        if label.startswith("GB"):
            data = game_boy(label, tag, tiles, maps)
        elif label == "NES":
            data = nrom(tag, tiles, maps)
        else:
            data = lorom(tag, tiles, maps)
        yield label, core, tag, f"SQ Panel {label}.{suffix}", data


def publish_programs(folder, programs):
    files = list(programs)
    folder.mkdir()
    for _, _, _, name, data in files:
        path = folder / name
        with path.open("xb") as stream:
            stream.write(data)
        if path.read_bytes() != data:
            raise OSError(f"readback failed for {path}")
        print(hashlib.sha256(data).hexdigest(), name)


def publish(folder):
    publish_programs(folder, patterns())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="new directory for the optional test files")
    publish(cli.parse_args().directory)
