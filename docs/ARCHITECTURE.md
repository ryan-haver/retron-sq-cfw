# Inside SQ Unleashed

## Boot and recovery

The SQ uses a stock-derived boot chain and Linux 4.4.159. The [builder](../scripts/build/prepare_release.py) installs an explicit list of console files. [S12splash](../cfw/overlay/etc/init.d/S12splash) displays the [1280 × 720 logo](../cfw/overlay/etc/sq-unleashed.png) after device detection. On cold boot the launcher counts setup time toward the logo hold. A RESET restart skips it.

[S50retroarch](../cfw/overlay/etc/init.d/S50retroarch) starts one frontend. The primary program is RetroArch 1.16.0 with SQ-specific display patches. If video initialization fails in the supported recovery case, the older 1.7.4 menu gets one attempt. Read **Information → System Information** and the boot reports before deciding which frontend ran.

## Card layout

The compact reference image occupies 560,000 sectors of 512 bytes. The boot loader starts at sector 64. These inclusive ranges describe the compact image before expansion.

| GPT entry | Sectors | Use |
| --- | --- | --- |
| 1 | 8192–16383 | U-Boot |
| 2 | 16384–22527 | Trust firmware |
| 3 | 22528–38911 | Stock boot image |
| 4 | 38912–116735 | Read-only gzip SquashFS system and cores |
| 5 | 116736–423966 | Writable ext2 userdata, settings, saves, states and reports |
| 6 | 425984–559966 | Compact ROMS reservation before setup |

Only Universal can prepare the blank reservation at first boot. The [provisioner](../cfw/hardware/sq_provision.c) and [installer](../scripts/flash/Flash-RetronSQ.ps1) have different roles. See [first-boot rules](SQ-TEST.md#what-first-boot-can-change) before choosing one. Ordinary play uses a read-only ROMS volume. The menu starts in `/mnt/sdcard/Roms` when mounted, with `/userdata/rom` as its fallback.

## Game data

Partition 5 must be writable. Battery saves and states live under `/userdata/saves` and `/userdata/states`. Use distinct filenames for games loaded through the menu. Compare file contents before replacing any backup. The startup clock can be unreliable. Use states only with the core that created them.

The reader code requests a read-only mount and checks media identity. SQ 09 and later add a read-only loop layer and write-counter checks. The [SQ 08 observation](SQ-HARDWARE.md#sq-08-on-the-replacement-card) is why a physical game and independent save comparisons are still required. No cartridge writeback or flashcart library upload is part of this candidate. Keep the slot empty for the system-card checks.

## Project boundaries

- **Here** — SQ boot and storage, Buildroot patches, module selection, profiles, diagnostic programs, host utilities for the SQ, emulated acceptance tests and the [camera measurements](../controller/README.md).
- **Retro Controller Bridge** — PC input over the Makerdiary or a Radxa. The console tests use the fixed [USB layout](../controller/tests/arm/sq_input_v1.h) without requiring the bridge source.
- **Retro Joypad Receiver** — Joypad OS applications for Pico W and Pico 2 W, receiver electronics and the four-output power kit. The [SInput mapping](../cfw/overlay/userdata/retroarch/autoconfig/Joypad_SInput.cfg) stays with the console. No receiver firmware ships on the system card.

The [board experiment](../experiments/kernel/sq-board.patch) preserves a separate RESET pin and wireless-module proposal. It is outside the release kernel and has no effect on the reference image. The [library and transfer options](SQ-LIBRARY-PLAN.md) are also future work. The [stock-derived recovery experiment](../recovery/README.md) has its own builder and test harness, independent of SQ 12.
