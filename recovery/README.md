# Stock-derived recovery experiment

This separate cartless GB and GBC experiment comes from the SQ recovery branch at `3418cf9f9e6af9c86d961090be7cc4385a01ef1e`. The files here are independent of SQ 12 and its in-image RetroArch fallback. Nothing in the normal [Universal build](../docs/BUILD.md) selects this overlay or takes its output.

Use [image.py](image.py) to identify the six expected components from a matching stock image. The [isolated builder](build.py) reuses stock boot, graphics, audio and emulator components and stages only its own overlay. The intended primary core is VBA-M with mGBA as an alternative. The original development branch and private reports remain separate. Console boot, controller behavior, stereo and save persistence for this experiment remain unverified.

## Host checks

Python 3.11 or newer runs the tests against a dedicated temporary directory. From the project root, set `SCRATCH` to a new child of an existing private temporary directory outside the repository.

```sh
python3 -B recovery/test_recovery.py --scratch "$SCRATCH" -v
```

Full assembly requires a case-sensitive Linux workspace and tools for SquashFS, ext2, ELF inspection and preserving device nodes. See `python3 -B recovery/build.py --help` for explicit input, ownership and output arguments. Keep stock inputs read-only. Archive the report with its image. Do not substitute an experiment for the tested SQ 12 image.

## Lifecycle and storage containment

S50ui sources the restricted check_dumper library and directly calls RunGame.
It launches a cartless menu in the background, allowing rcS and the input daemon
to finish. Stock connector discovery (`modetest` and `av_helper`) is retained
for a boot call; unsolicited DRM launch events are disabled. Stock audio state,
`gb.txt`, and `Hyperkin_SQ.cfg` come from pristine userdata. The config preserves
the stock empty video context and sets Start+Select to enum **4**, as defined in
the selected 1.7.4 source. The stock binary contains the 1.7.4 version string;
live controller behavior remains a hardware gate.

Runtime requires p5 on **SD**, not eMMC, and verifies its actual mounted
major:minor, filesystem root, ext2 type, and both mount/superblock writable
options. Stacked mounts in either row order, ambiguous ancestors, child mounts,
subdirectory binds and p5 aliases are rejected. A read-only directory descriptor
must identify the same effective mount through Linux `/proc/self/fdinfo`;
missing or malformed kernel evidence fails closed. S21 mounts only after a
well-formed mount table proves absence and the underlying directory mount is
verified, then validates the new mount before creating storage directories.
Failed mounting does not trigger repair. Existing userdata scripts are never
sourced or bound over rootfs.
Existing save assets remain untouched; a missing config is an error.

All start/stop/reset operations serialize through one action lock. A process
record includes its kernel birth tick to avoid signalling a reused PID. Stop
requests normal RetroArch termination once, waits up to ten seconds for the
supervisor's wait/sync completion, then returns failure if unconfirmed. It never
force-kills, reboots, deletes ROMs, or starts a replacement after a failed stop.
Repeated stop/reset does not send a second TERM (stock's second signal can force
exit). Log output is drained continuously while retaining at most 128 KiB in RAM
per launch. Local SRAM and savestates are separate; explicit content launches
use content SHA256 subdirectories to avoid equal-basename collisions.

Repeated menu `start` is idempotent. Explicit `play` returns **75** while a
previous menu or game is alive, with instructions to stop it first; it leaves
that process and its content configuration untouched. `play` accepts exactly
`vbam|mgba` and a local GB/GBC content path; `play menu ...` is a usage error
(status **2**). A successful stop is required before changing games or cores.

The stock BusyBox configuration enables ash, awk, formatted stat, following
readlink, FIFO, SHA256, bounded head and fractional sleep. The mount check uses
POSIX awk and shell descriptor redirection; the supplied stock kernel source
exports `mnt_id` in `fs/proc/fd.c`. Host validation also exercises real Linux
descriptor inheritance under POSIX sh. No new target applet is required.

```sh
/etc/init.d/S50ui stop
/etc/init.d/S50ui play vbam /userdata/rom/permitted-test.gb
# Explicit alternative, after stopping:
/etc/init.d/S50ui play mgba /userdata/rom/permitted-test.gb
/etc/init.d/S50ui reset       # graceful exit and return to cartless menu
```

The controller can also browse local content from the menu. Manually selected
menu content uses the configured common saves/states directories; the content
hash collision protection applies to the explicit `play` entrypoint above.
Do not test same-basename different ROMs through menu selection in this milestone.

Disabled paths include S05, every S21 resize/repair fallback, USB cartridge
automount and mount/unmount hooks, cartridge writers/loaders, SD automount,
USB gadget event/init handlers, competing S50retroarch, and zram formatting.
Network startup is disabled for this local milestone. The binaries and libraries
used by the selected runtime are retained as a coherent stock set.
