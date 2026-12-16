"""Host fault tests. All created files live below an explicitly owned scratch root."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import image
from build import run, gzip_squashfs
from elf import ELF, resolve, closure
from prepare import configure, CONFIG, HERE

SCRATCH = None


def synthetic_elf(*, needed=(), imports=(), exports=(), version='GLIBC_2.26', provider=None,
                  flags=0x05000400, interpreter=None, runpath=None):
    """Small independent ELF fixtures with real dynamic/version section records."""
    strings = bytearray(b'\0')
    def add(s):
        pos = len(strings); strings.extend(s.encode()+b'\0'); return pos
    dynamic = b''.join(struct.pack('<iI', 1, add(n)) for n in needed)
    if runpath is not None: dynamic += struct.pack('<iI', 29, add(runpath))
    dynamic += bytes(8)
    symbols = bytes(16); versions = bytes(2)
    for name, defined in [(x, False) for x in imports]+[(x, True) for x in exports]:
        symbols += struct.pack('<IIIBBH', add(name), 1 if defined else 0, 0, 0x12, 0, 1 if defined else 0)
        versions += struct.pack('<H', 2 if provider or exports else 1)
    verneed = b''; verdef = b''
    if provider:
        verneed = struct.pack('<HHIII', 1, 1, add(provider), 16, 0)
        verneed += struct.pack('<IHHII', 0, 0, 2, add(version), 0)
    if exports:
        verdef = struct.pack('<HHHHIII', 1, 0, 2, 1, 0, 20, 0) + struct.pack('<II', add(version), 0)
    sections = [('.dynstr', bytes(strings)), ('.dynamic', dynamic), ('.dynsym', symbols),
                ('.gnu.version', versions), ('.gnu.version_r', verneed), ('.gnu.version_d', verdef)]
    names = b'\0'+b''.join(n.encode()+b'\0' for n,_ in sections)+b'.shstrtab\0'
    sections.append(('.shstrtab', names))
    data = bytearray(52 + (32 if interpreter else 0)); phoff = 52 if interpreter else 0
    if interpreter:
        encoded = interpreter.encode()+b'\0'; offset = len(data); data.extend(encoded)
        struct.pack_into('<IIIIIIII', data, 52, 3, offset, 0, 0, len(encoded), len(encoded), 0, 1)
    records = [bytes(40)]
    for name, body in sections:
        offset = len(data); data.extend(body)
        records.append(struct.pack('<IIIIIIIIII', names.index(name.encode()+b'\0'), 1, 0, 0, offset, len(body), 0, 0, 1, 0))
    shoff = len(data); data.extend(b''.join(records))
    data[:16] = b'\x7fELF\x01\x01\x01'+bytes(9)
    struct.pack_into('<HHIIIIIHHHHHH', data, 16, 3, 40, 1, 0, phoff, shoff, flags,
                     52, 32, int(bool(interpreter)), 40, len(records), len(records)-1)
    return bytes(data)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='case-', dir=SCRATCH)
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()  # Only this test's positively owned disposable subtree.

    def payloads(self):
        result = {}
        for name in image.INPUTS:
            p = self.root/name; p.write_bytes((name+'-test').encode()); result[name] = p
        return result

    def test_both_gpt_crcs_geometry_payload_hashes_and_corruption(self):
        payloads = self.payloads(); disk = self.root/'test-disk.img'
        manifest = image.assemble(payloads, disk)
        self.assertEqual(disk.stat().st_size, 286720000)
        image.audit_disk(disk, manifest)
        for offset in [512+16, (image.SECTORS-1)*512+16, 1024+40,
                       (image.SECTORS-33)*512+40, image.REGIONS['boot'][0]*512]:
            with disk.open('r+b') as f:
                f.seek(offset); old = f.read(1); f.seek(offset); f.write(bytes([old[0]^1]))
            with self.assertRaises(ValueError): image.audit_disk(disk, manifest)
            with disk.open('r+b') as f: f.seek(offset); f.write(old)
        image.audit_disk(disk, manifest)
        with self.assertRaises(ValueError): image.assemble(payloads, disk)

    def test_every_payload_upper_bound_before_output(self):
        payloads = self.payloads()
        for name in payloads:
            p = payloads[name]; original = p.read_bytes()
            with p.open('wb') as f: f.truncate(image.capacity(name)+1)
            output = self.root/'must-not-exist.img'
            with self.assertRaises(ValueError): image.assemble(payloads, output)
            self.assertFalse(output.exists())
            p.write_bytes(original)

    def test_missing_wrong_size_and_hash_inputs(self):
        p = self.root/'input'; p.write_bytes(b'abc')
        inputs = {'rootfs': ('input', 3, hashlib.sha256(b'abc').hexdigest())}
        with patch.dict(image.INPUTS, inputs, clear=True):
            self.assertEqual(image.verify_inputs(self.root)['rootfs'], p)
            p.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError, 'hash'): image.verify_inputs(self.root)
            p.write_bytes(b'long')
            with self.assertRaisesRegex(ValueError, 'size'): image.verify_inputs(self.root)
            p.unlink()
            with self.assertRaises(FileNotFoundError): image.verify_inputs(self.root)

    def test_required_subprocess_error_propagation_and_bounded_log(self):
        log = self.root/'command.log'
        with self.assertRaisesRegex(RuntimeError, 'exited 17'):
            run([sys.executable, '-c', 'import sys; print("x"*200000); sys.exit(17)'], log)
        self.assertLessEqual(log.stat().st_size, 65536)

    def test_configuration_restoration_and_separate_saves(self):
        old = 'input_menu_toggle_gamepad_combo = "3"\nlibretro_path = "bad"\nvideo_context_driver = "wayland"\n'
        cfg = configure(old+old+'custom_user_setting = "retained"\n')
        for key, value in CONFIG.items(): self.assertEqual(cfg.count(f'{key} = "{value}"'), 1)
        self.assertNotEqual(CONFIG['savefile_directory'], CONFIG['savestate_directory'])
        self.assertNotIn('libretro_path =', cfg)
        self.assertIn('custom_user_setting = "retained"', cfg)
        self.assertEqual(configure(cfg), configure(configure(cfg)))

    def test_wrong_squashfs_compression_rejected(self):
        p = self.root/'root.sqsh'; b = bytearray(96); b[:4] = b'hsqs'
        struct.pack_into('<HH', b, 28, 4, 0); struct.pack_into('<H', b, 20, 4)
        p.write_bytes(b)
        with self.assertRaisesRegex(ValueError, 'gzip'): gzip_squashfs(p)
        struct.pack_into('<H', b, 20, 1); p.write_bytes(b); gzip_squashfs(p)

    def test_per_provider_version_symbol_and_transitive_closure(self):
        (self.root/'usr/bin').mkdir(parents=True); (self.root/'lib').mkdir()
        app = self.root/'usr/bin/app'; provider = self.root/'lib/libc.so.6'
        app.write_bytes(synthetic_elf(needed=['libc.so.6'], imports=['function'], provider='libc.so.6'))
        provider.write_bytes(synthetic_elf(exports=['function'], flags=0x05000408, runpath=''))
        self.assertEqual(len(closure(self.root, ['/usr/bin/app'])['objects']), 2)
        # A numerically newer provider is not proof it defines the needed version.
        provider.write_bytes(synthetic_elf(exports=['function'], version='GLIBC_2.29'))
        with self.assertRaisesRegex(ValueError, 'does not define'): closure(self.root, ['/usr/bin/app'])
        provider.write_bytes(synthetic_elf(exports=['different_symbol']))
        with self.assertRaisesRegex(ValueError, 'missing libc.so.6:function'): closure(self.root, ['/usr/bin/app'])
        provider.write_bytes(synthetic_elf(exports=['function'], needed=['libmissing.so']))
        with self.assertRaisesRegex(ValueError, 'missing DT_NEEDED'): closure(self.root, ['/usr/bin/app'])
        provider.write_bytes(synthetic_elf(exports=['function'], flags=0x05000200))
        with self.assertRaisesRegex(ValueError, 'soft-float'): closure(self.root, ['/usr/bin/app'])
        provider.write_bytes(synthetic_elf(exports=['function'], flags=0x05000000))
        with self.assertRaisesRegex(ValueError, 'hard-float'): closure(self.root, ['/usr/bin/app'])
        provider.write_bytes(synthetic_elf(exports=['function']))
        app.write_bytes(synthetic_elf(interpreter='/lib/ld-linux.so.3'))
        with self.assertRaisesRegex(ValueError, 'wrong interpreter'): closure(self.root, ['/usr/bin/app'])

    def test_case_preserving_target_symlinks_and_escape(self):
        lib = self.root/'usr/lib'; lib.mkdir(parents=True)
        (lib/'provider').write_bytes(b'ELF')
        try:
            (lib/'libmali.so').symlink_to('provider')
            (lib/'libMali.so').symlink_to('libmali.so')
        except OSError as e:
            self.skipTest(f'host cannot preserve Linux case-distinct links: {e}')
        self.assertEqual(len(list(lib.glob('*'))), 3)
        self.assertEqual(resolve(self.root, '/usr/lib/libmali.so'), lib/'provider')
        self.assertEqual(resolve(self.root, '/usr/lib/libMali.so'), lib/'provider')
        (lib/'absolute').symlink_to('/usr/lib/provider')
        self.assertEqual(resolve(self.root, '/usr/lib/absolute'), lib/'provider')
        (lib/'escape').symlink_to('../../../outside')
        with self.assertRaises(ValueError): resolve(self.root, '/usr/lib/escape')

    def lifecycle_fixture(self):
        bash = shutil.which('bash') if os.name != 'nt' else r'C:\Program Files\Git\bin\bash.exe'
        if not bash or not Path(bash).exists(): self.skipTest('existing Bash required')
        # Fixtures mock only block-device stat/test and /proc prefix access. The
        # shipped launcher, lock, PID birth parsing, FIFO logger and signals run.
        for d in ['etc/init.d','usr/bin','usr/lib/libretro','userdata/retroarch','userdata/rom',
                  'dev','proc/self/fdinfo','run','sys/class/switch/h2w','sys/class/drm/card0-HDMI-A-1',
                  'sys/class/block/mmcblk0/device','mockbin']:
            (self.root/d).mkdir(parents=True, exist_ok=True)
        for p in (HERE/'overlay').rglob('*'):
            if p.is_file():
                dest = self.root/p.relative_to(HERE/'overlay'); dest.parent.mkdir(parents=True, exist_ok=True)
                # Bash supports the narrowly scoped test builtins via BASH_ENV.
                dest.write_text(p.read_text().replace('#!/bin/sh', '#!/bin/bash', 1), newline='\n')
                dest.chmod(0o755)
        (self.root/'userdata/retroarch/retroarch.cfg').write_text('config_save_on_exit = "false"\n')
        (self.root/'dev/mmcblk0p5').write_text('fake block')
        (self.root/'sys/class/switch/h2w/state').write_text('0')
        (self.root/'sys/class/drm/card0-HDMI-A-1/status').write_text('connected')
        (self.root/'sys/class/block/mmcblk0/device/type').write_text('SD')
        for core in ['vbam','mgba']: (self.root/f'usr/lib/libretro/{core}_libretro.so').write_text('mock')
        for path in ['mockbin/amixer','usr/bin/drm-hotplug.sh']:
            (self.root/path).write_text('#!/bin/sh\nexit 0\n'); (self.root/path).chmod(0o755)
        (self.root/'mockbin/sync').write_text('#!/bin/sh\necho sync >> "$RQ_ROOT/events"\n')
        (self.root/'mockbin/sync').chmod(0o755)
        (self.root/'mockbin/start-stop-daemon').write_text('#!/bin/sh\necho input-daemon >> "$RQ_ROOT/events"\n')
        (self.root/'mockbin/start-stop-daemon').chmod(0o755)
        (self.root/'mockbin/mount').write_text('#!/bin/sh\necho mount-refused >> "$RQ_ROOT/events"\nexit 19\n')
        (self.root/'mockbin/mount').chmod(0o755)
        for forbidden in ['mkfs', 'mkfs.vfat', 'mkswap', 'fsck', 'e2fsck', 'resize2fs',
                          'sfdisk', 'reboot', 'hyperkin-loading', 'hyperkin-crc', 'killall']:
            p = self.root/'mockbin'/forbidden
            p.write_text('#!/bin/sh\necho FORBIDDEN >> "$RQ_ROOT/events"\nexit 77\n'); p.chmod(0o755)
        mock = '''#!/bin/bash
printf 'launch' >> "$RQ_ROOT/events"
printf ' <%s>' "$@" >> "$RQ_ROOT/events"
printf '\\n' >> "$RQ_ROOT/events"
trap 'echo flush >> "$RQ_ROOT/events"; exit 0' TERM
if [ -f "$RQ_ROOT/hang" ]; then trap 'echo term >> "$RQ_ROOT/events"' TERM; fi
trap 'echo flush >> "$RQ_ROOT/events"; exit 0' USR1
if [ -f "$RQ_ROOT/early-exit" ]; then exit 23; fi
head -c 200000 /dev/zero
while :; do sleep 0.1; done
'''
        (self.root/'usr/bin/retroarch').write_text(mock); (self.root/'usr/bin/retroarch').chmod(0o755)
        env_script = '''function [ {
  if command [ "$1" = -b ]; then command [ -f "$2" ];
  elif command [ "$1" = -r ] && command [[ "$2" == "$RQ_ROOT/proc/"*/stat ]]; then command [ -r "${2#"$RQ_ROOT"}" ];
  else command [ "$@"; fi
}
stat() { if command [ "$1" = -c ] && command [ "$2" = '%t %T' ]; then echo 'b3 5'; else command stat "$@"; fi; }
cat() { if command [[ "$1" == "$RQ_ROOT/proc/"*/stat ]]; then command cat "${1#"$RQ_ROOT"}"; else command cat "$@"; fi; }
'''.replace('command [[', '[[')
        (self.root/'mock-env').write_text(env_script)
        return bash

    def run_scenario(self, bash, scenario, timeout=45):
        script = self.root/'scenario.sh'; script.write_text(scenario, newline='\n')
        def bashpath(p):
            s = p.as_posix()
            return '/'+s[0].lower()+s[2:] if os.name == 'nt' else s
        result = subprocess.run([bash, bashpath(script), bashpath(self.root)], capture_output=True, text=True, timeout=timeout)
        self.assertEqual(result.returncode, 0, result.stdout[-3000:]+result.stderr[-5000:])
        return result

    def test_lifecycle_actual_entrypoint(self):
        bash = self.lifecycle_fixture()
        # Fail fast assertions in an actual shell; no block devices or card access.
        scenario = r'''set -eu
export RQ_ROOT="$1"
export BASH_ENV="$RQ_ROOT/mock-env"
export PATH="$RQ_ROOT/mockbin:$PATH"
. "$BASH_ENV"
ui="$RQ_ROOT/etc/init.d/S50ui"
reset="$RQ_ROOT/etc/reset-btn.sh"
mountinfo="$RQ_ROOT/proc/self/mountinfo"
base() { printf '1 0 0:1 / / ro - squashfs /dev/root ro\n' > "$mountinfo"; }
mounted() {
  base
  printf '10 1 179:5 / %s/userdata rw,noatime - ext2 /dev/mmcblk0p5 rw\n' "$RQ_ROOT" >> "$mountinfo"
  printf 'mnt_id:\t10\n' > "$RQ_ROOT/proc/self/fdinfo/3"
}
# Missing, wrong, readonly and bind-mounted userdata reject before any launch.
base
printf 'mnt_id:\t1\n' > "$RQ_ROOT/proc/self/fdinfo/3"
if bash "$ui" start; then exit 91; fi
if bash "$RQ_ROOT/etc/init.d/S21mountall.sh" start; then exit 101; fi
test "$(grep -c '^mount-refused' "$RQ_ROOT/events")" -eq 1
printf '10 1 179:6 / %s/userdata rw - ext2 /dev/mmcblk0p6 rw\n' "$RQ_ROOT" > "$mountinfo"
if bash "$ui" start; then exit 92; fi
printf '10 1 179:5 / %s/userdata ro - ext2 /dev/mmcblk0p5 ro\n' "$RQ_ROOT" > "$mountinfo"
if bash "$ui" start; then exit 93; fi
printf '10 1 179:5 /subdir %s/userdata rw - ext2 /dev/mmcblk0p5 rw\n' "$RQ_ROOT" > "$mountinfo"
if bash "$ui" start; then exit 94; fi
mounted
printf MMC > "$RQ_ROOT/sys/class/block/mmcblk0/device/type"
if bash "$ui" start; then exit 98; fi
printf SD > "$RQ_ROOT/sys/class/block/mmcblk0/device/type"
bash "$RQ_ROOT/etc/init.d/rcS"
test "$(cat "$RQ_ROOT/run/recovery-init.status")" = 0
grep input-daemon "$RQ_ROOT/events"
# This line is the rcS continuation proxy: emulator is still running.
echo init-continued >> "$RQ_ROOT/events"
bash "$ui" start
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq 1
test "$(wc -c < "$RQ_ROOT/run/retron-recovery/retroarch.log")" -le 131072
bash "$reset"
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq 2
bash "$ui" stop
test "$(grep -c '^flush' "$RQ_ROOT/events")" -eq 2
test "$(grep -c '^sync' "$RQ_ROOT/events")" -eq 2
# Populated userdata and scripts are preserved and never executed.
printf 'precious SRAM' > "$RQ_ROOT/userdata/retroarch/saves/prior.srm"
printf 'exit 88' > "$RQ_ROOT/userdata/custom_check_dumper.sh"
printf 'synthetic content A' > "$RQ_ROOT/userdata/rom/test.gb"
bash "$ui" play vbam "$RQ_ROOT/userdata/rom/test.gb"
grep 'vbam_libretro.so' "$RQ_ROOT/events"
cp "$RQ_ROOT/run/retron-recovery/content.cfg" "$RQ_ROOT/first-content.cfg"
bash "$ui" stop
printf 'synthetic content B' > "$RQ_ROOT/userdata/rom/test.gb"
bash "$ui" play mgba "$RQ_ROOT/userdata/rom/test.gb"
if cmp -s "$RQ_ROOT/first-content.cfg" "$RQ_ROOT/run/retron-recovery/content.cfg"; then exit 95; fi
bash "$ui" stop
test "$(cat "$RQ_ROOT/userdata/retroarch/saves/prior.srm")" = 'precious SRAM'
if bash "$ui" play unknown "$RQ_ROOT/userdata/rom/test.gb"; then exit 96; fi
# lock contention fails without launching a second emulator
mkdir "$RQ_ROOT/run/retron-recovery/action.lock"
if bash "$ui" start; then exit 97; fi
rmdir "$RQ_ROOT/run/retron-recovery/action.lock"
# PID reuse/foreign process: different birth must never be signalled.
printf '%s 1\n' "$$" > "$RQ_ROOT/run/retron-recovery/game.pid"
printf 0 > "$RQ_ROOT/run/retron-recovery/exited"
bash "$ui" stop
kill -0 "$$"
# A hung emulator must survive the bounded stop failure, with no replacement.
touch "$RQ_ROOT/hang"
bash "$ui" start
before=$(grep -c '^launch' "$RQ_ROOT/events")
if bash "$ui" stop; then exit 99; fi
if bash "$ui" reset; then exit 100; fi
test "$(grep -c '^term' "$RQ_ROOT/events")" -eq 1
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq "$before"
read -r own_pid own_birth < "$RQ_ROOT/run/retron-recovery/game.pid"
kill -0 "$own_pid"
kill -USR1 "$own_pid"
sleep 0.3
bash "$ui" stop
rm "$RQ_ROOT/hang"
touch "$RQ_ROOT/early-exit"
if bash "$ui" start; then sleep 0.3; fi
test -f "$RQ_ROOT/run/retron-recovery/exited"
if grep -q FORBIDDEN "$RQ_ROOT/events"; then exit 102; fi
echo lifecycle-pass
'''
        result = self.run_scenario(bash, scenario)
        self.assertIn('lifecycle-pass', result.stdout)

    def test_mount_rejections_actual_s21_and_s50(self):
        bash = self.lifecycle_fixture()
        root = self.root.as_posix()
        if os.name == 'nt': root = '/'+root[0].lower()+root[2:]
        base = '1 0 0:1 / / ro - squashfs /dev/root ro\n'
        good = f'10 1 179:5 / {root}/userdata rw,noatime - ext2 /dev/mmcblk0p5 rw\n'
        wrong = f'11 1 0:9 / {root}/userdata rw - tmpfs tmpfs rw\n'
        cases = {
            'stacked-valid-first': base+good+wrong,
            'stacked-valid-last': base+wrong+good,
            'stacked-same-device': base+good+good.replace('10 1', '11 1'),
            'wrong-device': base+good.replace('179:5', '179:6'),
            'wrong-filesystem': base+good.replace('ext2', 'ext4'),
            'mount-readonly': base+good.replace('rw,noatime', 'ro,noatime'),
            'superblock-readonly': base+good[:-3]+'ro\n',
            'conflicting-options': base+good.replace('rw,noatime', 'rw,ro'),
            'conflicting-superblock-options': base+good[:-3]+'rw,ro\n',
            'duplicate-options': base+good.replace('rw,noatime', 'rw,rw'),
            'subdirectory-bind': base+good.replace('179:5 / ', '179:5 /subdir '),
            'whole-root-bind-alias': base+good+f'11 1 179:5 / {root}/alias rw - ext2 /dev/mmcblk0p5 rw\n',
            'child-mount': base+good+wrong.replace('/userdata ', '/userdata/retroarch '),
            'malformed-separator': base+good.replace(' - ', ' '),
            'truncated': base+good.split(' - ')[0]+'\n',
            'malformed-unrelated-row': base+good+'unverifiable\n',
            'missing-root-row': good,
            'empty': '',
            'unreadable': None,
            'effective-hidden-mount': base+good,
            'missing-fdinfo': base+good,
            'malformed-fdinfo': base+good,
            'duplicate-fdinfo': base+good,
            'unverified-absent': base,
            'p5-already-mounted-elsewhere': base+good.replace('/userdata ', '/alias '),
        }
        before = {p.relative_to(self.root/'userdata').as_posix(): p.read_bytes()
                  for p in (self.root/'userdata').rglob('*') if p.is_file()}
        for name, mountinfo in cases.items():
            with self.subTest(name=name):
                info = self.root/'proc/self/mountinfo'
                if mountinfo is None: info.unlink(missing_ok=True)
                else: info.write_text(mountinfo)
                fdinfo = self.root/'proc/self/fdinfo/3'
                fdinfo.write_text('mnt_id:\t10\n')
                if name in ('effective-hidden-mount', 'unverified-absent'): fdinfo.write_text('mnt_id:\t99\n')
                if name == 'missing-fdinfo': fdinfo.unlink()
                if name == 'malformed-fdinfo': fdinfo.write_text('mnt_id:\t10 garbage\n')
                if name == 'duplicate-fdinfo': fdinfo.write_text('mnt_id:\t10\nmnt_id:\t10\n')
                self.run_scenario(bash, r'''set -eu
export RQ_ROOT="$1" BASH_ENV="$1/mock-env" PATH="$1/mockbin:$PATH"
for entry in S21mountall.sh S50ui; do
  if bash "$RQ_ROOT/etc/init.d/$entry" start; then echo "accepted $entry"; exit 90; fi
done
test ! -e "$RQ_ROOT/events"
test ! -e "$RQ_ROOT/userdata/rom/new.gb"
''')
                after = {p.relative_to(self.root/'userdata').as_posix(): p.read_bytes()
                         for p in (self.root/'userdata').rglob('*') if p.is_file()}
                self.assertEqual(before, after)
                self.assertFalse((self.root/'userdata/retroarch/saves').exists())

    def test_s21_verified_mount_and_boot_failure_containment(self):
        bash = self.lifecycle_fixture()
        self.run_scenario(bash, r'''set -eu
export RQ_ROOT="$1" BASH_ENV="$1/mock-env" PATH="$1/mockbin:$PATH"
printf '1 0 0:1 / / ro - squashfs /dev/root ro\n' > "$RQ_ROOT/proc/self/mountinfo"
printf 'mnt_id:\t1\n' > "$RQ_ROOT/proc/self/fdinfo/3"
# Failed mounting must still let rcS reach the input daemon, without any launch.
if bash "$RQ_ROOT/etc/init.d/rcS"; then exit 90; fi
test "$(cat "$RQ_ROOT/run/recovery-init.status")" != 0
test "$(grep -c '^mount-refused' "$RQ_ROOT/events")" -eq 1
grep input-daemon "$RQ_ROOT/events"
if grep -q '^launch' "$RQ_ROOT/events"; then exit 91; fi
test ! -d "$RQ_ROOT/userdata/retroarch/saves"
# A successful mount command alone is insufficient: revalidation still applies.
printf '#!/bin/sh\nexit 0\n' > "$RQ_ROOT/mockbin/mount"
if bash "$RQ_ROOT/etc/init.d/S21mountall.sh" start; then exit 92; fi
test ! -d "$RQ_ROOT/userdata/retroarch/saves"
# Emulate the kernel evidence transition of a successful initial p5 mount.
printf '%s\n' '#!/bin/sh' \
  'printf "10 1 179:5 / %s/userdata rw - ext2 /dev/mmcblk0p5 rw\n" "$RQ_ROOT" >> "$RQ_ROOT/proc/self/mountinfo"' \
  'printf "mnt_id:\t10\n" > "$RQ_ROOT/proc/self/fdinfo/3"' \
  'echo mounted >> "$RQ_ROOT/events"' > "$RQ_ROOT/mockbin/mount"
bash "$RQ_ROOT/etc/init.d/S21mountall.sh" start
bash "$RQ_ROOT/etc/init.d/S21mountall.sh" start
test "$(grep -c '^mounted' "$RQ_ROOT/events")" -eq 1
test -d "$RQ_ROOT/userdata/retroarch/saves"
test -d "$RQ_ROOT/userdata/retroarch/states"
''')

    @unittest.skipIf(os.name == 'nt', 'requires actual Linux proc fdinfo and POSIX sh')
    def test_effective_mount_fd_inheritance_on_linux(self):
        self.lifecycle_fixture()
        userdata = self.root/'userdata'
        fd = os.open(userdata, os.O_RDONLY | os.O_DIRECTORY)
        try:
            info = Path(f'/proc/self/fdinfo/{fd}').read_text()
            mount_id = next(line.split()[1] for line in info.splitlines() if line.startswith('mnt_id:'))
        finally:
            os.close(fd)
        (self.root/'proc/self/fdinfo/3').symlink_to('/proc/self/fdinfo/3')
        # Run the shipped function under POSIX sh with real inherited fdinfo,
        # without synthetic block identities or opening any block device.
        script = '. "$RQ_ROOT/etc/check_dumper.sh"; userdata_effective_mount "$1"'
        for expected, status in [(mount_id, 0), (str(int(mount_id)+1), 1)]:
            result = subprocess.run(['sh', '-c', script, 'check-fd', expected],
                                    env={**os.environ, 'RQ_ROOT': str(self.root)},
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)

    def test_explicit_play_busy_and_validation_actual_s50(self):
        bash = self.lifecycle_fixture()
        self.run_scenario(bash, r'''set -eu
export RQ_ROOT="$1" BASH_ENV="$1/mock-env" PATH="$1/mockbin:$PATH"
ui="$RQ_ROOT/etc/init.d/S50ui"
printf '1 0 0:1 / / ro - squashfs /dev/root ro\n10 1 179:5 / %s/userdata rw - ext2 /dev/mmcblk0p5 rw\n' "$RQ_ROOT" > "$RQ_ROOT/proc/self/mountinfo"
printf 'mnt_id:\t10\n' > "$RQ_ROOT/proc/self/fdinfo/3"
printf synthetic > "$RQ_ROOT/userdata/rom/test.gb"
# The fixture owns the emulator; settle it even if a regression assertion fails.
cleanup() {
  . "$RQ_ROOT/mock-env"
  . "$RQ_ROOT/etc/check_dumper.sh"
  if game_alive; then kill -USR1 "$game_pid"; sleep 0.3; fi
  bash "$ui" stop || :
}
trap cleanup EXIT
bash "$ui" start
bash "$ui" start
old_pid=$(cat "$RQ_ROOT/run/retron-recovery/game.pid")
for core in vbam mgba; do
  status=0
  bash "$ui" play "$core" "$RQ_ROOT/userdata/rom/test.gb" 2> "$RQ_ROOT/busy.txt" || status=$?
  test "$status" -eq 75
  grep 'S50ui stop' "$RQ_ROOT/busy.txt"
  test "$(cat "$RQ_ROOT/run/retron-recovery/game.pid")" = "$old_pid"
done
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq 1
test ! -e "$RQ_ROOT/run/retron-recovery/content.cfg"
for core in menu unknown; do
  status=0
  bash "$ui" play "$core" "$RQ_ROOT/userdata/rom/test.gb" || status=$?
  test "$status" -eq 2
done
bash "$ui" stop
for core in menu unknown; do
  status=0
  bash "$ui" play "$core" "$RQ_ROOT/userdata/rom/test.gb" || status=$?
  test "$status" -eq 2
done
for content in "$RQ_ROOT/userdata/rom/missing.gb" "$RQ_ROOT/userdata/rom/../outside.gb" "$RQ_ROOT/userdata/rom/test.gba"; do
  if bash "$ui" play vbam "$content"; then exit 91; fi
done
if bash "$ui" play vbam; then exit 92; fi
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq 1
for core in vbam mgba; do
  bash "$ui" play "$core" "$RQ_ROOT/userdata/rom/test.gb"
  old_pid=$(cat "$RQ_ROOT/run/retron-recovery/game.pid")
  old_config=$(cat "$RQ_ROOT/run/retron-recovery/content.cfg")
  status=0
  bash "$ui" play "$core" "$RQ_ROOT/userdata/rom/test.gb" || status=$?
  test "$status" -eq 75
  test "$(cat "$RQ_ROOT/run/retron-recovery/game.pid")" = "$old_pid"
  test "$(cat "$RQ_ROOT/run/retron-recovery/content.cfg")" = "$old_config"
  bash "$ui" stop
done
test "$(grep -c '^launch' "$RQ_ROOT/events")" -eq 3
test "$(grep -c '^flush' "$RQ_ROOT/events")" -eq 3
test "$(grep -c '^sync' "$RQ_ROOT/events")" -eq 3
''')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--scratch', required=True)
    args, remaining = parser.parse_known_args()
    SCRATCH = Path(args.scratch).resolve(); SCRATCH.mkdir(exist_ok=True)
    unittest.main(argv=[sys.argv[0]]+remaining)
