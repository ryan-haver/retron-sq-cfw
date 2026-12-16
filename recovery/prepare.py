"""Explicit stock-only overlay and final filesystem policy checks."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat

from image import require, digest
from elf import resolve

HERE = Path(__file__).resolve().parent
DISABLED = [
    'etc/init.d/S05expand', 'etc/init.d/S11zram', 'etc/init.d/S40network',
    'etc/init.d/S50usbdevice', 'etc/init.d/S50retroarch',
    'usr/bin/cartridge_mount.sh', 'usr/bin/saves_watcher.sh',
    'usr/share/usbmount/usbmount', 'usr/bin/hyperkin-loading', 'usr/bin/hyperkin-crc',
    'usr/bin/usbdevice',
]
DISABLED_RULES = [
    'lib/udev/rules.d/usbmount.rules', 'lib/udev/rules.d/61-sd-cards-auto-mount.rules',
    'lib/udev/rules.d/61-usbdevice.rules', 'etc/udev/rules.d/60-drm.rules',
]
STUB = '#!/bin/sh\n# Disabled for local stock recovery; no storage or cartridge action.\nexit 0\n'
RUNTIME_LINKS = {
    'dev/log': '../tmp/log', 'etc/mtab': '../proc/self/mounts',
    'etc/resolv.conf': '../tmp/resolv.conf',
    'data': 'userdata', 'misc': '/dev/block/by-name/misc',
    'sdcard': 'mnt/sdcard', 'udisk': 'media/usb0',
    'var/cache': '../tmp', 'var/lock': '../tmp', 'var/log': '../tmp',
    'var/run': '../run', 'var/spool': '../tmp', 'var/tmp': '../tmp',
    'var/lib/misc': '../../tmp',
}
CONFIG = {
    'libretro_directory': '/usr/lib/libretro',
    'libretro_info_path': '/usr/lib/libretro',
    'rgui_browser_directory': '/userdata/rom',
    'savefile_directory': '/userdata/retroarch/saves',
    'savestate_directory': '/userdata/retroarch/states',
    'system_directory': '/userdata/retroarch/system',
    'joypad_autoconfig_dir': '/userdata/retroarch/autoconfig',
    'input_menu_toggle_gamepad_combo': '4',
    'input_enable_hotkey_btn': 'nul', 'input_menu_toggle_btn': 'nul',
    'video_context_driver': '', 'menu_driver': 'rgui',
    'autosave_interval': '5', 'config_save_on_exit': 'false',
    'savefiles_in_content_dir': 'false', 'savestates_in_content_dir': 'false',
    'savestate_auto_save': 'false', 'savestate_auto_load': 'false',
}
ASSETS = ['asound.state', 'gb.txt', 'retroarch/autoconfig/Hyperkin_SQ.cfg']


def write(root, name, text, mode=0o755):
    file = root/name
    require(not file.is_symlink(), f'overlay cannot replace symlink: {name}')
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding='utf-8', newline='\n'); file.chmod(mode)


def configure(text):
    # Replace each key exactly once, removing ambiguous duplicate assignments.
    keys = set(CONFIG) | {'libretro_path'}
    lines = [line for line in text.splitlines()
             if line != '# Local stock recovery policy' and
             (not (m := re.match(r'^\s*([a-zA-Z0-9_]+)\s*=', line)) or m[1] not in keys)]
    return '\n'.join(lines) + '\n# Local stock recovery policy\n' + ''.join(
        f'{key} = "{value}"\n' for key, value in CONFIG.items())


def prepare(root, userdata):
    root = Path(root); userdata = Path(userdata)
    assets = {p: digest(userdata/p) for p in ASSETS}
    original = {}
    for file in (HERE/'overlay').rglob('*'):
        if file.is_file():
            name = file.relative_to(HERE/'overlay').as_posix()
            old = root/name
            original[name] = digest(old) if old.is_file() and not old.is_symlink() else None
            write(root, name, file.read_text(), 0o644 if name == 'etc/fstab' else 0o755)
    for name in DISABLED:
        write(root, name, STUB)
    for name in DISABLED_RULES:
        write(root, name, '# Disabled in the local recovery milestone.\n', 0o644)
    for subdir in ['etc/usbmount/mount.d', 'etc/usbmount/umount.d']:
        for file in (root/subdir).iterdir():
            if file.is_file(): write(root, file.relative_to(root).as_posix(), STUB)
    write(root, 'etc/usbmount/usbmount.conf', 'ENABLED=0\n', 0o644)
    # Keep the stock connector/audio implementation for an explicit boot call.
    # Drop only dumper sourcing and both reentry calls, never delete modetest.
    drm = root/'usr/bin/drm-hotplug.sh'
    text = drm.read_text()
    require(text.count('$(RunGame)') == 2, 'unexpected stock DRM reentry shape')
    text = text.replace('source /etc/check_dumper.sh', '# No emulator reentry')
    text = text.replace('$(RunGame)', ': # UI is owned by S50ui')
    write(root, 'usr/bin/drm-hotplug.sh', text)
    # SquashFS is read-only, not a writable ext2 root. No mount-all user media.
    inittab = (root/'etc/inittab').read_text().replace('mount -o remount,rw /', 'mount -o remount,ro /')
    write(root, 'etc/inittab', inittab, 0o644)
    write(root, 'etc/default/logging', 'SYSLOGD_ARGS="-n -s 64 -b 1"\nKLOGD_ARGS="-n"\n', 0o644)
    cfg = userdata/'retroarch/retroarch.cfg'
    cfg.write_text(configure(cfg.read_text()), encoding='utf-8', newline='\n')
    for directory in ['rom', 'retroarch/saves', 'retroarch/states', 'retroarch/system']:
        (userdata/directory).mkdir(parents=True, exist_ok=True)
    require({p: digest(userdata/p) for p in ASSETS} == assets, 'pristine assets changed')
    return {'replaced_stock_scripts': original, 'pristine_userdata_assets': assets}


def inventory(root):
    result = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            file = Path(directory)/name; key = file.relative_to(root).as_posix()
            mode = file.lstat().st_mode
            if stat.S_ISLNK(mode): result[key] = {'link': os.readlink(file)}
            elif stat.S_ISREG(mode): result[key] = {'sha256': digest(file), 'mode': stat.S_IMODE(mode)}
            elif stat.S_ISCHR(mode): result[key] = {'char': file.lstat().st_rdev, 'mode': stat.S_IMODE(mode)}
            elif not stat.S_ISDIR(mode): raise ValueError(f'unexpected special file: {key}')
    return result


def audit_policy(root, userdata):
    root = Path(root); userdata = Path(userdata)
    require((root/'dev/console').is_char_device(), 'console character node missing')
    for name in ['usr/lib/libmali.so', 'usr/lib/libMali.so']:
        require((root/name).is_symlink(), f'case-distinct Mali link missing: {name}')
        require(resolve(root, '/'+name).is_file(), f'Mali link unresolved: {name}')
    require(os.readlink(root/'usr/lib/libMali.so') == 'libmali.so' and
            os.readlink(root/'usr/lib/libmali.so') == 'libmali-utgard-400-r7p0-r1p1-wayland.so',
            'stock Mali chain changed')
    unresolved = []
    for name, entry in inventory(root).items():
        if 'link' in entry and not resolve(root, '/'+name).exists():
            require(RUNTIME_LINKS.get(name) == entry['link'], f'unexpected broken link: {name} -> {entry["link"]}')
            unresolved.append({'path': name, 'runtime_target': entry['link']})
    for name in DISABLED:
        require((root/name).read_text() == STUB, f'disabled entrypoint changed: {name}')
    for name in DISABLED_RULES:
        require(not any(l.strip() and not l.startswith('#') for l in (root/name).read_text().splitlines()), f'active event rule: {name}')
    # Audit every init/event hook, not just the new library. Unknown hooks or
    # unreviewed text fail the packed inventory equality gate in build.py.
    hooks = []
    for subdir in ['etc/init.d', 'etc/udev/rules.d', 'lib/udev/rules.d', 'usr/lib/udev/rules.d',
                   'etc/usbmount/mount.d', 'etc/usbmount/umount.d']:
        for file in (root/subdir).glob('*'):
            if file.is_file(): hooks.append(file)
    hooks += [root/p for p in ['etc/check_dumper.sh', 'etc/reset-btn.sh', 'usr/bin/drm-hotplug.sh',
                               'usr/bin/headset-hotplug.sh', 'etc/inittab', 'etc/input-event-daemon.conf']]
    forbidden = re.compile(r'\b(?:mkfs(?:\.[\w]+)?|mkswap|fsck(?:\.[\w]+)?|e2fsck|resize2fs|ntfsfix|ntfsresize|fatresize|sfdisk|reboot|hyperkin-loading|hyperkin-crc|killall\s+(?:-9\s+)?retroarch)\b')
    for file in hooks:
        active = '\n'.join(l for l in file.read_text().splitlines() if not l.lstrip().startswith('#'))
        require(not forbidden.search(active), f'forbidden reachable operation: {file.relative_to(root)}')
        require('$(RunGame)' not in active and '$(ResetROM)' not in active, 'command-substitution launcher')
    for p in ASSETS: require((userdata/p).is_file(), f'missing pristine asset: {p}')
    cfg = (userdata/'retroarch/retroarch.cfg').read_text()
    for key, value in CONFIG.items():
        require(re.findall(r'^'+key+r'\s*=\s*"(.*)"\s*$', cfg, re.M) == [value], f'config drift: {key}')
    require('libretro_path =' not in cfg, 'misleading libretro_path')
    require(not list(root.rglob('*gambatte*')) and not list(root.rglob('*fceumm*')), 'incompatible replacement cores')
    return {'hooks': [p.relative_to(root).as_posix() for p in hooks], 'runtime_links': unresolved}
