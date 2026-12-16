#!/usr/bin/env python3
"""Assemble one declared stock-derived candidate; no Buildroot or device access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys

from image import (INPUTS, SIZE, require, regular, digest, verify_inputs, assemble,
                   extract_region, check_payloads, audit_disk)
from prepare import prepare, inventory, audit_policy, HERE, ASSETS
from elf import closure

TOOLS = ['unsquashfs', 'mksquashfs', 'debugfs', 'mke2fs', 'readelf', 'sh', 'stat']
ROOTS = ['/usr/bin/retroarch', '/usr/lib/libretro/vbam_libretro.so',
         '/usr/lib/libretro/mgba_libretro.so', '/usr/lib/libEGL.so.1',
         '/usr/lib/libGLESv2.so.2', '/usr/lib/libgbm.so.1',
         '/usr/bin/modetest', '/usr/bin/amixer', '/usr/sbin/alsactl',
         '/usr/bin/input-event-daemon', '/sbin/udevd', '/bin/busybox', '/bin/bash']


def run(args, log=None):
    """Propagate failures, drain all output, retain only a bounded tail."""
    process = subprocess.Popen([str(a) for a in args], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, env={**os.environ, 'LC_ALL': 'C'})
    tail = bytearray()
    while chunk := process.stdout.read(8192):
        tail.extend(chunk)
        if len(tail) > 65536: del tail[:-65536]
    status = process.wait()
    process.stdout.close()
    text = tail.decode(errors='replace')
    if log: Path(log).write_bytes(tail)
    if status: raise RuntimeError(f'{args[0]} exited {status}: {text[-4000:]}')
    return text


def check_case_sensitive(directory):
    # Must be a real Linux filesystem as well as preserve case and symlinks.
    fstype = run(['stat', '-f', '-c', '%T', directory]).strip()
    require(fstype in ('ext2/ext3', 'ext4', 'btrfs', 'xfs', 'overlayfs', 'tmpfs'),
            f'unsupported staging filesystem: {fstype}; use existing Linux storage')
    a = directory/'case-proof'; b = directory/'CASE-proof'; link = directory/'link-proof'
    try:
        a.write_text('lower'); b.open('x').write('upper'); link.symlink_to(a.name)
        require(a.read_text() == 'lower' and b.read_text() == 'upper', 'case collapse')
        require(link.is_symlink() and os.readlink(link) == a.name, 'symlink loss')
    finally:
        for p in (link, b, a):
            if p.is_symlink() or p.is_file(): p.unlink()
    return fstype


def footprint(directory):
    size = sum(p.lstat().st_size for p in directory.rglob('*') if not p.is_symlink() and p.is_file())
    require(size < 1024**3, f'task output exceeded 1 GiB: {size}')
    return size


def extract_root(source, target, log):
    run(['unsquashfs', '-no-progress', '-d', target, source], log)
    require((target/'usr/lib/libmali.so').is_symlink() and
            (target/'usr/lib/libMali.so').is_symlink(), 'case-distinct Mali extraction failed')


def extract_userdata(source, target, log):
    target.mkdir()
    # debugfs reads the immutable regular image without -w; no loop/mount needed.
    require('"' not in str(target) and '\n' not in str(target), 'unsafe debugfs path')
    text = run(['debugfs', '-R', f'rdump / "{target}"', regular(source)], log)
    require(not any(s in text.lower() for s in ['short read', 'permission denied', 'not found', 'error']),
            'debugfs reported extraction error')
    require((target/'retroarch/retroarch.cfg').stat().st_size > 90000, 'userdata extraction incomplete')


def gzip_squashfs(path):
    with regular(path).open('rb') as f: head = f.read(96)
    require(head[:4] == b'hsqs', 'missing SquashFS magic')
    require(struct.unpack_from('<H', head, 20)[0] == 1, 'SquashFS must use gzip')
    require(struct.unpack_from('<HH', head, 28) == (4, 0), 'unexpected SquashFS version')


def build(artifact_root, work_dir, owner):
    inputs = verify_inputs(artifact_root)  # Wrong inputs fail even without Linux.
    require(platform.system() == 'Linux', 'Linux case-sensitive extraction tools required')
    require(os.geteuid() == 0, 'root in existing Linux environment required for stock device-node extraction')
    missing = [t for t in TOOLS if not shutil.which(t)]
    require(not missing, f'missing existing tools: {missing}')
    work = Path(work_dir).resolve()
    artifact_root = Path(artifact_root).resolve()
    require(not work.is_relative_to(artifact_root) and not artifact_root.is_relative_to(work),
            'output must be isolated from input root')
    require(not work.is_relative_to(HERE.parent), 'put temporary output in owned payload, not source tree')
    require(not work.exists(), 'work directory must be new; never reuse old staging')
    work.mkdir(parents=False)
    (work/'OWNER.json').write_text(json.dumps({'owner': owner, 'purpose': 'stock recovery candidate',
        'budget_bytes': 1024**3, 'disposition': 'retain candidate/evidence for independent review'}))
    report = {'owner': owner, 'input_root': str(artifact_root), 'image_size': SIZE,
              'inputs': {n: {'path': str(p), 'sha256': digest(p), 'size': p.stat().st_size} for n,p in inputs.items()},
              'source': {p.relative_to(HERE).as_posix(): digest(p) for p in HERE.rglob('*')
                         if p.is_file() and '__pycache__' not in p.parts},
              'hardware_validated': False, 'tuple': 'stock boot/kernel + stock glibc/Mali/RetroArch + stock vbam; explicit mGBA alternative'}
    report['staging_filesystem'] = check_case_sensitive(work)
    logs = work/'logs'; logs.mkdir()
    root = work/'rootfs'; user = work/'userdata'
    extract_root(inputs['rootfs'], root, logs/'extract-root.txt')
    extract_userdata(inputs['userdata'], user, logs/'extract-user.txt')
    pristine_root = inventory(root)
    report['overlay'] = prepare(root, user)
    report['policy_staged'] = audit_policy(root, user)
    # Every stock binary/library is unchanged except explicitly disabled writer
    # executables. No ELF artifact from buildroot/output or host extraction enters.
    final_root = inventory(root); final_user = inventory(user)
    report['root_changes'] = {k: {'stock': pristine_root.get(k), 'candidate': v}
                              for k,v in final_root.items() if pristine_root.get(k) != v}
    for file in (root/'etc/init.d').glob('*'):
        if file.is_file() and file.read_bytes().startswith(b'#!'): run(['sh', '-n', file])
    for name in ['etc/check_dumper.sh', 'etc/reset-btn.sh']:
        run(['sh', '-n', root/name])
    footprint(work)
    sq = work/'rootfs.sqsh'; ud = work/'userdata.ext2'
    run(['mksquashfs', root, sq, '-noappend', '-comp', 'gzip', '-all-root', '-processors', '2', '-no-progress'], logs/'pack-root.txt')
    gzip_squashfs(sq)
    # Preallocate a new regular file only. Keep stock filesystem size; no live
    # expansion and no p6 preformat. Extra p5 capacity is intentionally unused.
    with ud.open('xb') as f: f.truncate(INPUTS['userdata'][1])
    regular(ud)
    run(['mke2fs', '-F', '-t', 'ext2', '-b', '1024', '-O', '^metadata_csum,^64bit',
         '-L', 'userdata', '-d', user, ud], logs/'pack-user.txt')
    payloads = {**inputs, 'rootfs': sq, 'userdata': ud}
    check_payloads(payloads)
    candidate = work/'retron-sq-local-recovery.img.partial'
    report['components'] = assemble(payloads, candidate)
    # Re-read actual final image regions, then extract both independently. Compare
    # entire file/link inventories; audit the final bytes, not only staging.
    audit_sq = work/'packed-rootfs.sqsh'; audit_ud = work/'packed-userdata.ext2'
    extract_region(candidate, 'rootfs', sq.stat().st_size, audit_sq)
    extract_region(candidate, 'userdata', ud.stat().st_size, audit_ud)
    gzip_squashfs(audit_sq)
    packed_root = work/'packed-rootfs'; packed_user = work/'packed-userdata'
    extract_root(audit_sq, packed_root, logs/'unpack-final-root.txt')
    extract_userdata(audit_ud, packed_user, logs/'unpack-final-user.txt')
    require(inventory(packed_root) == final_root, 'packed rootfs differs from declared staging')
    require(inventory(packed_user) == final_user, 'packed userdata differs from declared staging')
    report['policy_final'] = audit_policy(packed_root, packed_user)
    report['elf_closure'] = closure(packed_root, ROOTS)
    # Independent standard parser evidence for every checked ELF object.
    for i, obj in enumerate(report['elf_closure']['objects']):
        run(['readelf', '-h', '-A', '-d', '-V', '-W', packed_root/obj['path'].lstrip('/')], logs/f'readelf-{i:02}.txt')
    require({p: digest(packed_user/p) for p in ASSETS} == report['overlay']['pristine_userdata_assets'], 'packed userdata asset drift')
    require(verify_inputs(artifact_root) == inputs, 'source input changed during build')
    audit_disk(candidate, report['components'])
    report['peak_retained_bytes_before_cleanup'] = footprint(work)
    report['sha256'] = digest(candidate)
    final = work/'retron-sq-local-recovery.img'
    report['image'] = str(final)
    # Link is an atomic no-clobber publication on the same owned Linux filesystem.
    os.link(candidate, final); candidate.unlink()
    report['status'] = 'host content gates passed; independent acceptance and hardware pending'
    (work/'candidate-report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'image': str(final), 'sha256': report['sha256'], 'bytes': SIZE,
                      'report': str(work/'candidate-report.json')}, indent=2))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact-root', required=True)
    parser.add_argument('--work-dir', required=True, help='new child of registered task-owned Linux output')
    parser.add_argument('--owner', required=True, help='storage artifact ID and Task ID')
    args = parser.parse_args()
    try: build(args.artifact_root, args.work_dir, args.owner)
    except Exception as error:
        print(f'RECOVERY FAILED: {error}', file=sys.stderr); sys.exit(1)
