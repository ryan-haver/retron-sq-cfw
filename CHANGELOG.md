# SQ Unleashed change log

## v1.0.0-rc.1 · SQ 12 Universal with Ethernet

This source prerelease targets SD card play with the cartridge slot empty. Stable 1.0.0 still requires physical cartridge play and an independent comparison of the cartridge save before and after play.

- Released display buffers when returning from a game to the menu. Kept the HDMI retry and recovery menu.
- Included original SQ Check and SQ Path diagnostics. Added optional SQ Panels and SQ Motion generators for four more systems.
- Kept Ethernet in the build and diagnostics disabled until per-card enrollment.
- Separated accessory development from the console. Preserved the console-side SInput profile, camera tools and virtual controller test fixture.
- Pinned the [kernel source tree](docs/BUILD.md#check-out-the-source) with the original input header link and vendor line endings. The experimental board patch is outside the boot image.
- Verified the [final SQ 12 backup](docs/SQ-HARDWARE.md#sq-12-final-backup) after six ten-minute sessions. All nine reports matched the network copies and all 11 save and state files passed verification.

See the [physical record](docs/SQ-HARDWARE.md), [offline comparison](docs/REMEDIATION.md) and [build instructions](docs/BUILD.md) for results and limits.

## Earlier checkpoints

| Build | Change |
| --- | --- |
| SQ 11 | Universal first-boot expansion on a spare card and startup clock checks |
| SQ 10 | HDMI mode retry, six-core console checks and cold-boot persistence |
| SQ 09 | Additional read-only reader protection and counter checks |
| SQ 07–08 | Wired drivers, restricted diagnostics and reader cleanup. Two unexpected reader writes observed on SQ 08. |
| SQ 04–05 | SQ Unleashed artwork, timed startup and refreshed reader status |
| SQ 02–03 | Controller, stereo and save checks. gpSP dynamic recompilation disabled by default after a core-switch crash. |

The earlier v3.8.x filenames identify development images. Use the exact build name, size and digest to distinguish them.
