"""Generate optional controller and battery tests for four SQ emulated systems.

Hold left or right to move across the rail. Each step takes four emulated
frames. Close and reopen the content to restore the same position. These
programs are deliberately separate from the six SQ 12 comparison files.
"""
import argparse
from math import isqrt
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sq_patterns as panels
from sq_patterns import little


FONT = {
    **panels.GLYPHS,
    "H": (17, 17, 17, 31, 17, 17, 17),
    "0": (14, 17, 19, 21, 25, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14),
    "4": (2, 6, 10, 18, 31, 2, 2), "7": (31, 1, 2, 4, 8, 8, 8),
    "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17),
    "O": (14, 17, 17, 17, 17, 17, 14),
    " ": (0,) * 7, "<": (2, 4, 8, 16, 8, 4, 2), ">": (8, 4, 2, 1, 2, 4, 8),
}

POD = (
    "0000000330000000",
    "0000000330000000",
    "0000000110000000",
    "0000222222220000",
    "0002222222222000",
    "0022000000002200",
    "0020012002100200",
    "0020012002100200",
    "1020000000000201",
    "1122222222222211",
    "0111222332221110",
    "0011111111111100",
    "0000330000330000",
    "0000330000330000",
    "0000100000010000",
    "0000000000000000",
)


def geometry(label):
    width = 160 if label.startswith("GB") else 256
    height = 144 if width == 160 else (240 if label == "NES" else 224)
    return width, height, (width - 128) // 2, height // 2


def screen(label, restored, position=None):
    """Reference frame in the same four palette indices as the panel tests."""
    w, h, left, y = geometry(label)
    pixels = [bytearray(w) for _ in range(h)]

    def rect(x, top, width, height, color):
        assert 0 <= x < x+width <= w and 0 <= top < top+height <= h
        for line in pixels[top:top+height]:
            line[x:x+width] = bytes([color])*width

    def word(text, x, top, color, size=1):
        for letter in text:
            for row, bits in enumerate(FONT[letter]):
                for col in range(5):
                    if bits & (16 >> col):
                        rect(x + size*col, top + size*row, size, size, color)
            x += 6*size

    # Leave room around the picture for HDMI overscan.
    small = w == 160
    top = 10 if small else 23
    pad = 12 if small else 26
    word("SQ " + label, pad, top, 2)
    accent = 2 if label == "GB" else 3
    rect(w-pad-36, top-2, 36, 11, 1 if restored else accent)
    word("AGAIN" if restored else "FIRST", w-pad-33, top, 0)
    rect(pad + 6*(4+len(label)), top+3, w-2*pad-42-6*(4+len(label)), 1, 1)

    size = 3 if small else 4
    title = (w - 35*size) // 2
    word("MOTION", title, top+17, 1, size)
    word("MOTION", title, top+15, 2, size)
    for x in (title-10, w-title+8):
        rect(x, top+22, 1, 7, 3)
        rect(x-3, top+25, 7, 1, 3)

    if not small:
        for x, dy in ((18, 33), (55, 23), (75, 34), (130, 25), (159, 37), (229, 29)):
            rect(x, y-dy, 2, 2, 1)
        for x, dy in ((38, 32), (103, 28), (205, 35)):
            rect(x, y-dy, 1, 5, 2)
            rect(x-2, y-dy+2, 5, 1, 2)

    # Low ridge below the title, with a setting sun and a blank lane above the rail.
    for dy in range(-8, 9):
        half = isqrt(81 - dy*dy)
        rect(left+90-half, y-10+dy, 2*half+1, 1, 3)
    for x in range(0, w):
        a = 14 - abs((x+7) % 52 - 26)
        b = 12 - abs(x % 39 - 19)
        ridge = max(2, a, b)
        rect(x, y-ridge, 1, ridge, 1)
        if ridge >= 11:
            rect(x, y-ridge, 1, 2, 2)
    rect(0, y-1, w, 1, 0)
    if position is not None:
        assert 0 <= position <= 14
        for dy, line in enumerate(POD):
            x = left + position*8
            pixels[y+dy][x:x+16] = bytes(map(int, line))
    rect(left+2, y+17, 124, 2, 1)
    for tick in range(15):
        pos = left + tick*8 + 7
        if tick in (0, 14):
            rect(pos-1, y+16, 4, 7, 3)
        else:
            rect(pos, y+17, 2, 4, 2 if tick == 7 else 1)
    for tick in (0, 7, 14):
        text = str(tick)
        x = left + tick*8 + 8 - 3*len(text)
        word(text, x, y+27 if small else y+28, 2 if tick == 7 else accent)
    scale = 1 if small else 2
    footer = h-23 if small else y+55
    word("< LEFT", w//2 - scale*41, footer, 2, scale)
    word("RIGHT >", w//2 + scale*4, footer, 2, scale)
    rect(w//2-1, footer+3*scale, 2, 2, 3)
    return pixels


def strip(label):
    """Store two rows with 14 empty tiles on either side of the pod."""
    tiles, maps = panels.tile_maps(label, [screen(label, False), screen(label, True),
                                          screen(label, False, 0)])
    _, _, left, top = geometry(label)
    size = len(maps) // 3
    step = 2 if label == "SNES" else 1
    blank = maps[:size:step]
    active = maps[2*size::step]
    rows = bytearray()
    for dy in range(2):
        idx = (top//8 + dy) * 32 + left//8
        assert blank[idx:idx+16] == bytes(16)
        rows += bytes(14) + active[idx:idx+2] + bytes(16)
    return tiles, maps[:2*size], bytes(rows), (top//8)*32 + left//8


class Loop:
    """Resolve signed 8-bit branch offsets in the two short input loops."""
    def __init__(self):
        self.code = bytearray()
        self.labels = {}
        self.refs = {}

    def emit(self, text, data=b""):
        self.code += bytes.fromhex(text) + data

    def mark(self, name):
        assert name not in self.labels
        self.labels[name] = len(self.code)

    def branch(self, opcode, label):
        self.emit(opcode)
        self.refs[len(self.code)] = label
        self.code.append(0)

    def finish(self):
        for index, label in self.refs.items():
            offset = self.labels[label] - index - 1
            assert -128 <= offset <= 127
            self.code[index] = offset & 255
        return bytes(self.code)


def gb_loop(rom, pc, rows, origin):
    # The panel setup already selected the correct map and enabled SRAM.
    # C holds a column from 0 to 14. A missing or torn position starts at 0.
    rom[0x3000:0x3040] = rows
    p = Loop()
    p.emit("0e 00 fa 01 a0 fe 02")
    p.branch("20", "begin")
    p.emit("fa 02 a0 fe 0f")
    p.branch("30", "begin")
    p.emit("47 fa 03 a0 a8 3c")
    p.branch("20", "begin")
    p.emit("48")
    p.mark("begin")
    p.emit("06 04")  # B counts four distinct vertical blanks.
    p.mark("visible")
    p.emit("f0 44 fe 90")
    p.branch("30", "visible")
    p.mark("vblank")
    p.emit("f0 44 fe 90")
    p.branch("38", "vblank")
    p.emit("05")
    p.branch("20", "visible")
    # Select the directional half of JOYP and allow time for it to settle.
    p.emit("3e 20 e0 00 f0 00 f0 00 f0 00 2f e6 03 fe 01")
    p.branch("20", "left")
    p.emit("79 fe 0e")
    p.branch("30", "draw")
    p.emit("0c")
    p.branch("18", "draw")
    p.mark("left")
    p.emit("fe 02")
    p.branch("20", "draw")
    p.emit("79 b7")
    p.branch("28", "draw")
    p.emit("0d")
    p.mark("draw")
    # Deselect both key rows, then save the position and its complement.
    p.emit("3e 30 e0 00 79 ea 02 a0 2f ea 03 a0")
    # Copy the two 16-tile windows from ROM to the active background.
    p.emit("3e 0e 91 6f 26 30")
    for row in range(2):
        if row:
            p.emit("7d c6 10 6f")
        p.emit("11", little(0x9800 + origin + row*32))
        p.emit("06 10 2a 12 13 05 20 fa")
    p.emit("c3", little(pc + p.labels["begin"]))
    return p.finish()


def console_loop(rom, pc, rows, origin, snes):
    # Both the NES and the 65816 in 8-bit mode can use the same movement
    # code. Direct-page bytes 2 and 3 hold position and serial pad data.
    base = 0x3100 if snes else 0x1a00
    rom[base:base+64] = rows
    p = Loop()

    def ram(load, addr):
        if snes:
            p.emit("af" if load else "8f", bytes([addr, 0, 0x70]))
        else:
            p.emit("ad" if load else "8d", bytes([addr, 0x60]))

    p.emit("a9 00 85 02")
    ram(True, 1)
    p.emit("c9 02")
    p.branch("d0", "setup")
    ram(True, 2)
    p.emit("c9 0f")
    p.branch("b0", "setup")
    p.emit("49 ff 85 03")
    ram(True, 3)
    p.emit("c5 03")
    p.branch("d0", "setup")
    p.emit("49 ff 85 02")
    p.mark("setup")
    if snes:
        # Automatic joypad read. Advance VRAM address on low byte writes.
        p.emit("a9 01 8d 00 42 9c 15 21")
    p.mark("begin")
    p.emit("a2 04")
    p.mark("wait")
    if snes:
        p.emit("ad 12 42 30 fb ad 12 42 10 fb")
    else:
        p.emit("2c 02 20 10 fb")
    p.emit("ca")
    p.branch("d0", "wait")
    if snes:
        # Let auto-read start, wait until idle, then sample JOY1H.
        p.emit("a0 ff 88 d0 fd ad 12 42 29 01 d0 f9 ad 19 42")
    else:
        # Latch controller 1 and shift all eight buttons through carry.
        p.emit("a9 01 8d 16 40 a9 00 8d 16 40 a2 08 ad 16 40 4a 26 03 ca d0 f7 a5 03")
    # The two low bits are identical on both systems. 1 moves right and
    # 2 moves left. Opposing input and a released pad leave the pod still.
    p.emit("29 03 c9 01")
    p.branch("d0", "left")
    p.emit("a5 02 c9 0e")
    p.branch("b0", "draw")
    p.emit("e6 02")
    p.branch("d0", "draw")
    p.mark("left")
    p.emit("c9 02")
    p.branch("d0", "draw")
    p.emit("a5 02")
    p.branch("f0", "draw")
    p.emit("c6 02")
    p.mark("draw")
    p.emit("a5 02")
    ram(False, 2)
    p.emit("49 ff")
    ram(False, 3)
    for row in range(2):
        address = (0x1000 if snes else 0x2000) + origin + row*32
        if snes:
            p.emit("a9", bytes([address & 255]))
            p.emit("8d 16 21 a9", bytes([address >> 8]))
            p.emit("8d 17 21")
        else:
            p.emit("a9", bytes([address >> 8]))
            p.emit("8d 06 20 a9", bytes([address & 255]))
            p.emit("8d 06 20")
        p.emit("a9 0e 38 e5 02 aa a0 10 bd", little(0x8000 + base + row*32))
        p.emit("8d", little(0x2118 if snes else 0x2007))
        p.emit("e8 88 d0 f6")
    if not snes:
        p.emit("a9 00 8d 05 20 8d 05 20")
    p.emit("4c", little(pc + p.labels["begin"]))
    return p.finish()


def programs():
    for label, (extension, core, tag) in panels.SYSTEMS.items():
        tiles, maps, rows, origin = strip(label)
        # A distinct tag prevents accepting the original panel as a prior run.
        tag |= 0x80

        def loop(rom, pc):
            if label.startswith("GB"):
                return gb_loop(rom, pc, rows, origin)
            return console_loop(rom, pc, rows, origin, label == "SNES")

        if label.startswith("GB"):
            data = panels.game_boy(label, tag, tiles, maps, loop=loop)
        elif label == "NES":
            data = panels.nrom(tag, tiles, maps, loop=loop)
        else:
            data = panels.lorom(tag, tiles, maps, loop=loop, size_code=7)
        yield label, core, tag, f"SQ Motion {label}.{extension}", data


def publish(folder):
    panels.publish_programs(folder, programs())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="new folder for the optional tests")
    publish(cli.parse_args().directory)
