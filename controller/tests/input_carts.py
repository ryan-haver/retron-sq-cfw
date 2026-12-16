"""Original NROM and LoROM controller tests. No external assets are used.

Both programs strobe $4016 and shift in two standard controllers. They write
the sequence of changes in pages 0 and 1 of battery RAM. The emulator runs
them only inside the disposable ARM guest. No copy is made on a game card.
"""
import re


def button_logger(snes):
    # Reset leaves the 65C816 in emulation mode. Use 8-bit registers throughout.
    code = bytearray.fromhex("78 d8")  # SEI, CLD
    if snes:
        code.extend(bytes.fromhex("a9 80 8d 00 21"))  # forced blank, $2100
    else:
        code.extend(bytes.fromhex("a9 00 8d 00 20 8d 01 20"))  # disable PPU

    def save(p, addr, indexed=False):
        if snes:  # STA long or long,X in bank $70
            code.extend((0x9F if indexed else 0x8F, addr, p, 0x70))
        else:  # STA absolute or absolute,X at $6000
            code.extend((0x9D if indexed else 0x8D, addr, 0x60 + p))

    # Each player has a 5-byte zero-page record. Two scratch bytes, previous
    # low and high bytes, then a byte count of logged transitions (two per entry).
    for p in range(2):
        code.extend((0xA9, 0xA6))
        save(p, 0)
        code.extend((0xA9, 0))
        save(p, 1)
        for k in range(5):
            code.extend((0x85, 5*p+k))
    repeat = len(code)
    # Poll once per video frame. An unconstrained loop can straddle two core
    # frames mid-shift and report a torn transition on a multi-button chord.
    if snes:
        code.extend(bytes.fromhex("2c 12 42 30 fb 2c 12 42 10 fb"))  # HVBJOY bit 7
    else:
        code.extend(bytes.fromhex("2c 02 20 10 fb"))  # PPUSTATUS bit 7, clear on read
    code.extend(bytes.fromhex("a9 01 8d 16 40 a9 00 8d 16 40"))  # strobe 1, then 0
    code.extend((0xA2, 16 if snes else 8))  # LDX
    shift = len(code)
    for p in range(2):
        # LDA $4016/$4017, LSR into carry, ROL into the low and high bytes.
        code.extend((0xAD, 0x16+p, 0x40, 0x4A, 0x26, p*5))
        if snes:
            code.extend((0x26, p*5+1))
    code.extend((0xCA, 0xD0, (shift - len(code) - 3) & 255))  # DEX, BNE
    for p in range(2):
        z = p * 5
        if snes:
            # Discard four reserved bits following R.
            code.extend((0xA5, z, 0x29, 0xF0, 0x85, z))
        code.extend((0xA5, z, 0xC5, z+2, 0xD0, 6,       # compare low
                     0xA5, z+1, 0xC5, z+3, 0xF0, 0))  # compare high, skip if equal
        skip = len(code) - 1
        code.extend((0xA6, z+4, 0xE0, 0xFA, 0xB0, 0))  # LDX, CPX, BCS if full
        full = len(code) - 1
        for k in range(2):
            code.extend((0xA5, z+k, 0x85, z+2+k))
            save(p, 2+k, indexed=True)
        code.extend((0xE8, 0xE8, 0x86, z+4, 0x8A))  # INX, INX, STX, TXA
        save(p, 1)
        for branch in (skip, full):
            code[branch] = len(code) - branch - 1
    code.extend((0x4C, repeat, 0x80))  # JMP repeat
    return code


def make_cartridge(folder, kind):
    if kind == "nes":
        code = button_logger(False)
        rom = bytearray(16 + 16384 + 8192)
        rom[:9] = b"NES\x1a\x01\x01\x02\x00\x01"
        rom[16:16+len(code)] = code
        rom[16+16384-6:16+16384] = b"\x00\x80" * 3
        name = "ports.nes"
    elif kind == "snes":
        code = button_logger(True)
        # A 256 KiB LoROM is within the header size range this core displays.
        rom = bytearray(256 * 1024)
        rom[:len(code)] = code
        rom[0x7FC0:0x7FD5] = b"SQ PAD CHECK".ljust(21)
        rom[0x7FD5:0x7FE0] = bytes.fromhex("20 02 08 03 01 01 00 ff ff 00 00")
        rom[0x7FFA:0x8000] = b"\x00\x80" * 3
        checksum = sum(rom) & 65535
        rom[0x7FDC:0x7FDE] = (checksum ^ 65535).to_bytes(2, "little")
        rom[0x7FDE:0x7FE0] = checksum.to_bytes(2, "little")
        name = "ports.sfc"
    else:
        raise ValueError(kind)
    (folder / name).write_bytes(rom)


def verify_cartridge(lines, kind):
    # Independently expressed in each machine's native serial button order.
    # East, south, select, start, up, down, left, right, up+right+east.
    if kind == "nes":
        expected = [0x80, 0x40, 0x20, 0x10, 8, 4, 2, 1, 0x89]
    else:
        # SNES adds west, north, L, R.
        expected = [0x80, 0x8000, 0x2000, 0x1000, 0x800, 0x400, 0x200, 0x100,
                    0x980, 0x4000, 0x40, 0x20, 0x10]
    logs = [[], []]
    for line in lines:
        match = re.fullmatch(r"SQ CART ([12])((?: [0-9A-F]{4})+)", line)
        if match:
            logs[int(match[1])-1].extend(int(x, 16) for x in match[2].split())
    wanted = [[item for value in order for item in (value, 0)]
              for order in (expected, expected[4:] + expected[:4])]
    if sorted(logs) != sorted(wanted):
        raise ValueError(f"{kind} port logs {logs}, expected {wanted} in either order")
    print(f"{kind} two serial ports, {len(expected)} presses and releases on each, verified")
