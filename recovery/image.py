"""Bounded regular-file GPT assembly. This module never opens a block device."""
import hashlib
import os
from pathlib import Path
import stat
import struct
import uuid
import zlib

SECTOR = 512
SECTORS = 560000
SIZE = SECTORS * SECTOR
ROOT_GUID = '614e0000-0000-4b53-8000-1d28000054a9'
DISK_GUID = 'e180af36-4b41-4757-bd10-a6fb1bda96ae'
LINUX = '0fc63daf-8483-4772-8e79-3d69d8477de4'
BASIC = 'ebd0a0a2-b9e5-4433-87c0-68b6b72699c7'
PARTITIONS = [
    ('uboot', 8192, 16383), ('trust', 16384, 22527),
    ('boot', 22528, 38911), ('rootfs', 38912, 116735),
    ('userdata', 116736, 423966), ('ROMS', 425984, 559966),
]
REGIONS = {'idbloader': (64, 8191), **{n: (a, b) for n, a, b in PARTITIONS}}
INPUTS = {
    'rootfs': ('retron-sq-stock-extracted/partitions/rootfs.img', 39845888,
               '10035e55e6defac5d184c2634970dc04248cdc5a37941e2fd78f7278489de392'),
    'userdata': ('retron-sq-stock-extracted/partitions/userdata.img', 68157440,
                 'e7cc8d2f53de0e2b4202c8a71e58322fff8198d50e0dcc443db79f32d986bb7b'),
    'boot': ('firmware/boot-stock.img', 8388608,
             'f911da5413e67f5bf23b0c796ccb97bdf4a09d4c7a040bb246ab4ad18ba9d469'),
    'uboot': ('firmware/uboot.img', 4194304,
              'ce109d3cce9c1e11cbc3fa55bac0703ac749fb8a4ad05c0551b092403ffbd9c7'),
    'trust': ('firmware/trust.img', 3145728,
              'f21ddb9782d9b4e3fe9b099b63a9576d7d28b25156fc9ae973f51801ed85ebdc'),
    'idbloader': ('rockdev/idbloader-original.img', 131072,
                  '646acecf52e4b8fbf3a7fbdc8aa0cbd8166f0ca94536d8aa13ded0e5ef17d6b2'),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def regular(path):
    path = Path(path)
    require(not path.is_symlink() and stat.S_ISREG(path.stat().st_mode),
            f'not a regular non-symlink file: {path}')
    return path


def digest(path):
    with regular(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify_inputs(root):
    result = {}
    for name, (relative, size, expected) in INPUTS.items():
        path = regular(Path(root) / relative)
        require(path.stat().st_size == size, f'{name}: input size mismatch')
        require(digest(path) == expected, f'{name}: input hash mismatch')
        result[name] = path
    return result


def capacity(name):
    a, b = REGIONS[name]
    return (b - a + 1) * SECTOR


def check_payloads(payloads):
    require(set(payloads) == set(INPUTS), 'exactly six named payloads required')
    for name, path in payloads.items():
        length = regular(path).stat().st_size
        require(0 < length <= capacity(name), f'{name}: payload exceeds region or empty')


def table():
    entries = bytearray(16384)
    for i, (name, first, last) in enumerate(PARTITIONS):
        unique = ROOT_GUID if name == 'rootfs' else str(uuid.uuid5(uuid.UUID(DISK_GUID), name))
        entry = struct.pack('<16s16sQQQ72s', uuid.UUID(BASIC if name == 'ROMS' else LINUX).bytes_le,
                            uuid.UUID(unique).bytes_le, first, last, 0, name.encode('utf-16le'))
        entries[i * 128:(i + 1) * 128] = entry
    return bytes(entries)


def header(current, alternate, entries_lba, entries):
    data = bytearray(struct.pack('<8sIIIIQQQQ16sQIII', b'EFI PART', 0x10000, 92, 0, 0,
        current, alternate, 34, SECTORS - 34, uuid.UUID(DISK_GUID).bytes_le,
        entries_lba, 128, 128, zlib.crc32(entries)))
    struct.pack_into('<I', data, 16, zlib.crc32(data))
    return bytes(data).ljust(SECTOR, b'\0')


def assemble(payloads, destination):
    """Create an unpublished candidate, then verify all bytes written and GPT."""
    check_payloads(payloads)  # No output file exists before all bounds pass.
    destination = Path(destination)
    require(not destination.exists(), 'refusing to overwrite output')
    manifest = {n: {'size': Path(p).stat().st_size, 'sha256': digest(p)} for n, p in payloads.items()}
    entries = table()
    with destination.open('xb') as f:
        f.truncate(SIZE)
        mbr = bytearray(SECTOR)
        mbr[446:462] = struct.pack('<B3sB3sII', 0, b'\0\2\0', 0xee, b'\xff'*3, 1, SECTORS - 1)
        mbr[510:] = b'\x55\xaa'
        for offset, data in [(0, mbr), (512, header(1, SECTORS-1, 2, entries)),
                             (1024, entries), ((SECTORS-33)*512, entries),
                             ((SECTORS-1)*512, header(SECTORS-1, 1, SECTORS-33, entries))]:
            f.seek(offset); f.write(data)
        for name, path in payloads.items():
            f.seek(REGIONS[name][0] * SECTOR)
            with regular(path).open('rb') as src:
                count = 0
                while block := src.read(1024 * 1024):
                    count += len(block)
                    require(count <= manifest[name]['size'], f'{name}: input grew during copy')
                    f.write(block)
        f.flush(); os.fsync(f.fileno())
    audit_disk(destination, manifest)
    return manifest


def audit_disk(path, manifest):
    require(regular(path).stat().st_size == SIZE, 'wrong whole-image size')
    expected = table()
    with Path(path).open('rb') as f:
        mbr = f.read(SECTOR)
        require(mbr[510:] == b'\x55\xaa' and mbr[450] == 0xee, 'bad protective MBR')
        require(struct.unpack_from('<II', mbr, 454) == (1, SECTORS-1), 'bad MBR bounds')
        for current, alternate, lba in [(1, SECTORS-1, 2), (SECTORS-1, 1, SECTORS-33)]:
            f.seek(current * SECTOR); h = bytearray(f.read(SECTOR))
            fields = struct.unpack_from('<8sIIIIQQQQ16sQIII', h)
            require(fields[0:3] == (b'EFI PART', 0x10000, 92), 'bad GPT header')
            crc = fields[3]; struct.pack_into('<I', h, 16, 0)
            require(zlib.crc32(h[:92]) == crc, 'GPT header CRC mismatch')
            require(fields[4:9] == (0, current, alternate, 34, SECTORS-34), 'bad GPT geometry')
            require(fields[9] == uuid.UUID(DISK_GUID).bytes_le, 'bad disk GUID')
            require(fields[10:13] == (lba, 128, 128), 'bad GPT array geometry')
            f.seek(lba * SECTOR); actual = f.read(16384)
            require(zlib.crc32(actual) == fields[13], 'GPT array CRC mismatch')
            require(actual == expected, 'unexpected partition geometry/type/GUID')
        for name, entry in manifest.items():
            require(0 < entry['size'] <= capacity(name), f'{name}: bad manifest bounds')
            f.seek(REGIONS[name][0] * SECTOR)
            remaining = entry['size']; h = hashlib.sha256()
            while remaining:
                chunk = f.read(min(1024*1024, remaining))
                require(chunk, 'short payload read'); h.update(chunk); remaining -= len(chunk)
            require(h.hexdigest() == entry['sha256'], f'{name}: packed hash mismatch')
        # Optional p6 deliberately has no filesystem and no boot dependency.
        f.seek(REGIONS['ROMS'][0] * SECTOR)
        remaining = capacity('ROMS')
        while remaining:
            block = f.read(min(1024*1024, remaining)); remaining -= len(block)
            require(block and not any(block), 'p6 unexpectedly populated')


def extract_region(image, name, size, destination):
    require(0 < size <= capacity(name), 'extract exceeds region')
    with regular(image).open('rb') as src, Path(destination).open('xb') as out:
        src.seek(REGIONS[name][0] * SECTOR)
        while size:
            data = src.read(min(size, 1024*1024)); require(data, 'short image')
            out.write(data); size -= len(data)
