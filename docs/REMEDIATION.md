# RetroN SQ project review and remediation plan

## Current priority and later library management

The [SQ 09 cable test](SQ-HARDWARE.md#sq-09-cable-loss-video-failure-and-reset) exposed a video failure on return to the menu. [SQ 10 recovered a real display interruption](SQ-HARDWARE.md#sq-10-cable-loss-and-hdmi-recovery) and completed 25 menu returns over two boots. Keep the cartridge slot empty. A separate reader test with expendable media is still needed to evaluate the [SQ 08 reader counters](SQ-HARDWARE.md#sq-08-on-the-replacement-card). The EverDrive update is deferred.

After the core console checks pass, compare the [game transfer and agent options](SQ-LIBRARY-PLAN.md). The two requested modes are a small test library on userdata and a large library on ROMS during maintenance. The EverDrive's removable microSD has a separate workflow. No upload or agent server is enabled.

### What is left to verify

| Goal | Evidence on the physical SQ | Remaining check |
| --- | --- | --- |
| Start without a cartridge and use the system card | [SQ 11](SQ-HARDWARE.md#sq-11-on-a-separate-16-gb-spare) booted twice. Both GPTs, the expanded FAT32 partition and first-boot files matched on the PC. The second boot skipped setup and showed the logo for 3.37 seconds. | Expansion has been tested on one 16 GB card. Keep backups when testing other capacities. |
| Play, save and resume | [SQ 12](SQ-HARDWARE.md#sq-12-reset-and-quit) restored both saves after RESET and cold boot. All six cores completed [ten-minute sessions](SQ-HARDWARE.md#sq-12-endurance-runs). The [final backup](SQ-HARDWARE.md#sq-12-final-backup) verified all 11 save and state files. | Test longer, more demanding games and track repeated launches. In [20 NES returns](SQ-HARDWARE.md#sq-12-repeated-nes-motion-launches), resident memory grew by 1,692 KiB in the first ten and 12 KiB in the next ten. |
| Control and observe the console | The Makerdiary registered all 12 controls. The operator confirmed stereo. Both bench Ethernet adapters worked. After [offline play](SQ-HARDWARE.md#sq-12-without-ethernet), the original pairing recovered. All nine reports matched the powered-off card. | Reproduce the separate [virtual SSH pairing failure](#december-16-follow-up-on-the-original-sq-12-image). Ordinary cards remain unenrolled. |
| Check video smoothness | The [SQ 10 and SQ 11 logs](SQ-HARDWARE.md#video-submissions-on-sq-10-and-sq-11) show 17–28% of submissions dropped by the video thread during four long runs. Game logic continued to advance. | [SQ 12](SQ-HARDWARE.md#sq-12-reset-and-quit) still showed drops in short runs. During the [ten-minute SNES run](SQ-HARDWARE.md#sq-12-longer-snes-run), all 16 movements completed and resident memory held steady. Check HDMI cadence and sound under load before changing defaults. |
| Preserve cartridges and their saves | The EverDrive exposed its loader. [SQ 08](SQ-HARDWARE.md#sq-08-with-the-plugable-at-power-on) counted two writes. The newer protective loop passed virtual tests. | Use an expendable cartridge with independent before and after readbacks. Keep valued flashcarts out. Check the initial probe, delayed copy, RESET, release and the local save separately. |

The [library and driver upgrade](#later-milestone-for-libraries-and-drivers), transfers, agent tools and the EverDrive firmware update remain separate follow-up work.

## Offline recovery check

The [report viewer](SQ-TEST.md#verify-a-saved-userdata-backup) can now reopen the logical volume in memory and check a recovery set after removing the card. It detected inconsistent allocation totals in [three earlier captures](SQ-HARDWARE.md#recovery-from-saved-userdata) even though every exported file matched. The [tests](../tests/test_sq_userdata.py) cover wrong manifests, invalid compressed data, incorrect sizes, divergent content, legacy offsets, an unconfirmed shutdown and inconsistent allocation counts. The card reader still checks both GPTs before reading a physical disk.

## SNES cleanup for the next source build

The [SQ 12 comparison](SQ-HARDWARE.md#sq-12-menu-measurements) prompted a separate check of the emulator cores. The pinned Snes9x 2005 source (`878f1ce5`) allocates three pairs of tile caches. Its shutdown loop frees only two. The 8-bit cache and its flags account for **132,096 bytes per launch**. A Windows process running the core without RetroArch reproduced the growth. This is independent of the display cleanup and does not explain the NES readings on the console.

The [bench patch](../buildroot/board/hyperkin/retron_sq/bench-patches/libretro-snes9x2005/0001-release-all-sq-tile-caches.patch) releases all three pairs and the temporary title buffer. It also uses the original allocation when setup stops before adjusting the ROM pointer. The [regression test](../tests/test_sq_snes_memory.py) compiles the original and patched memory functions against a [counting fixture](../tests/arm/sq_snes_memory_test.c). It reproduced exactly 132,096 retained bytes before the patch. Afterward it checked 100 complete cycles, each of 11 possible allocation failures and a second cleanup call. All passed on Windows x64. LLVM 19.1.5 also parsed the source and fixture for the Cortex-A7 with the Linaro 6.3.1 headers. Both ARM lifecycle checks passed in the [December 16 follow-up](#december-16-follow-up-on-the-original-sq-12-image). Run `python -IB tests/test_sq_snes_memory.py -v` in a Visual Studio x64 developer shell or a Linux SDK shell. With both tools available the Linux test also uses `arm-linux-gnueabihf-gcc` and `qemu-arm`.

Each comparison below used 64 launches of SQ Panel SNES at 48 frames per launch. Only the memory object changed between builds. The table compares the medians of the first and last eight readings of Windows process private memory, in KiB.

| Core lifecycle | Original | Patched |
| --- | ---: | ---: |
| Unload and reload the modules each time | 2,190 → 8,926 | 2,692 → 2,692 |
| Keep the modules loaded between sessions | 4,480 → 10,874 | 4,640 → 4,640 |

FIRST and SAVED frame hashes matched across builds. The 8 KiB saves had the expected system tag and launch marker. The [SQ Motion stress test](../tests/check_motion.py) also passed 66 cases per system with the patched SNES core. The same Windows host showed no comparable trend in NES private memory. The Windows allocator, the emulator alone and the console's frontend each measure different things. The [virtual SNES Motion result](#sq-12-offline-results) is still open.

**Scope.** The patch is staged separately. SQ 12, its normal rebuild path and all published images are unchanged. To compare the ARM core in a fresh, configured SDK output, use both patch directories for that isolated target. Keep the normal SQ 12 build directory separate.

```sh
make -C buildroot O="$out" BR2_PRIMARY_SITE="file://$(realpath buildroot)/dl" \
  BR2_GLOBAL_PATCH_DIR="board/hyperkin/retron_sq/patches board/hyperkin/retron_sq/bench-patches" \
  libretro-snes9x2005
```

Verify that the patch appears in the Buildroot log. Repeat the ARM lifecycle test and the boot, input, display, save and menu checks before adopting the change in a new numbered image. The physical SQ and its SD card have never run this patch.

## SQ 12 display memory investigation

SQ 11 reported stable available memory during each timed panel check. It reported less after successive returns to the same menu. For example, starting the NES panel again from History and closing it cost 7,228 KiB. The SQ recorded a 1,280 × 720 framebuffer with a 5,120-byte stride. Two such buffers occupy 7,200 KiB. This similarity motivated a test of buffer ownership. Available memory alone cannot identify an allocation.

The pinned RetroArch 1.16.0 KMS code kept its final front buffer locked through EGL destruction and could return the same buffer twice on a mode change. [Mesa's GBM contract](https://github.com/chaotic-cx/mesa-mirror/blob/main/src/gbm/main/gbm.c#L670-L723) calls for returning locked front buffers before destroying the associated EGL surface. The project’s local `mesa-17.3.6.tar.xz` also documents the release requirement in `src/gbm/main/gbm.c`.

The [fourth frontend patch](../buildroot/board/hyperkin/retron_sq/patches/retroarch/0004-release-sq-scanout-buffers.patch) clears the pending pointer after each completed flip, returns unused buffers when a page flip fails and releases each remaining lock before surface teardown. The [display test](../tests/test_sq_display.py) compiles the pinned swap and shutdown functions with a [buffer-counting fixture](../tests/arm/sq_scanout_test.c). SQ 11 left one lock outstanding on the first shutdown. The updated functions passed 100 restarts, double and triple buffering, and simulated allocation, mode change, queue and wait failures. Both native and emulated Cortex-A7 checks passed. Neither uses the physical Mali driver.

Select `-FromSource` or `--from-source` with fresh SDK output to build SQ 12. Builds reject a cached frontend missing the new marker. The stock build and repacks using SQ 10 remain SQ 11. The change keeps the existing RetroArch version, Linux kernel and emulator cores. The [physical comparison](SQ-HARDWARE.md#sq-12-menu-measurements) supports the change. Check the smaller remaining growth on NES before promoting it.

### SQ 12 candidate checks

The December 15 source build is `release_output/sq-12/RetroN-SQ-Universal-12-Ethernet.img`. Its 286,720,000 raw bytes have SHA-256 `ab8e6e56b3bf6ba665e07a580d26ec00259e0f83fbf657c30f4e022c1c64e675`. Keep the matching sidecars and six original tests together. The bundle contains no pairing data.

* The stock boot chain, kernel and SQ Unleashed artwork matched SQ 11. A section-by-section comparison of both extracted filesystems matched the runtime code and data of all six emulators and SQ Check. Four core files differed in debug or symbol metadata. Each of the 13 Ethernet modules and the reader loop module differed only in its build ID. RetroArch changed executable code as expected.
* The SDK passed 204 firmware tests at build time. The ARM checks verified all 29 startup scripts and their BusyBox commands, both logo geometries, the headless menu and stock recovery frontend. SQ Path passed a shared-save sequence through mGBA, gpSP, VBA-M and back to mGBA. Each of the four panels showed FIRST and SAVED. All 13 damaged fixtures were rejected. Simulated FAT32 layouts passed at 4 GiB and 64 GiB.
* Windows PowerShell 5.1 and PowerShell 7 each passed 47 build wrapper checks, 68 flash guards and 71 simulated installer cases. Both verified the candidate with `-ValidateOnly -ProvisionOnConsole` and `-WhatIf`. The changed diagnostic snapshot passed ShellCheck at warning level.
* The subsequent PC comparison tests use saved status or timed menu samples. Replaying all three [SQ 11 comparisons](SQ-HARDWARE.md#sq-11-timing-and-available-memory) reproduced the drops of 7,764, 7,228 and 8,252 KiB and excluded all three running games.
* Replaying all seven retained report lists against the verified SQ 11 exports distinguished five samples from the same session, RESET and final Quit on boot 2. Use `--check-session` to detect a change between or during menu measurements. A report export also checks the full list again before creating its destination.
* The offline comparison now checks report lists in saved status snapshots too. On both SQ 11 and SQ 12 the previous reader accepted a series crossing RESET because the kernel boot number stayed the same. The new reader rejected both series, including one with a status-only sample in the middle. The original three SQ 11 changes, eight SQ 12 idle readings and eleven SQ 12 NES menu readings reproduced unchanged. All 18 PC sampling tests passed.

**SNES test log.** Snes9x 2005 prints `[checksum ok] LoROM, Corrupt` for this particular 32 KiB panel. In the pinned source (`878f1ce5`, `source/memmap.c`), `Size()` prints that word for any size code below 7. The panel uses code 5 for its 32,768 bytes. Its checksum, complement, both expected frames and save reload passed. The file matches SQ 11 byte for byte. Investigate any checksum failure or similar warning on other files separately.

Use the [menu comparison procedure](SQ-ETHERNET.md#compare-returns-to-the-menu) to repeat the [physical measurements](SQ-HARDWARE.md#sq-12-menu-measurements). The virtual tests do not exercise the physical display controller, Mali driver or cartridge electronics.

### SQ 12 offline results

The December 15 run completed 22 jobs including the normal two-boot check after the optional Motion test stopped. Seventeen passed, four stopped with errors and one was skipped. Keep SQ 12 as a bench candidate. On the [physical console](SQ-HARDWARE.md#sq-12-comparison) this build paired successfully and returned all seven new counters. The virtual pairing issue remains open.

| Test | Observed result |
| --- | --- |
| [Two simulated SD boots per layout](../tests/smoke_sd.py) | Four layouts passed. The raw and relocated compact cards expanded. The PC-prepared card retained every byte of the installed ROMS volume. A marker at the physical end of a fourth card blocked expansion and survived both boots. In that case the SQ used local storage. Each pair preserved the loader, firmware and root filesystem and yielded eight complete reports. |
| Menu, History and saves | The PC-prepared card passed SQ Check → mGBA → gpSP → gpSP through History, the Close Content check and a backup with an empty title. The guest used a prebuilt virtual pad, a separate ARM Linux kernel and null audio and video. |
| [USB reader](../tests/smoke_reader.py) | The packed kernel passed the basic GBA, GB, GBC and 32 MiB GBA scenarios. Each ran FAT16, disconnect, reuse of the old device name on another port and return on FAT32. Both the disk and partition recorded zero writes. GB and GBC preserved local progress and the two snapshots. GBA saves remained separate snapshots. |
| [USB hubs](../tests/smoke_usb_hub.py) and [Ethernet](../tests/smoke_ethernet.py) | Single and nested hubs passed with and without a simulated gateway. Input and the shared SQ Path save worked across disconnect and reconnect. An unenrolled image passed adapter hotplug and shutdown with diagnostics off. |
| Unit checks | 216 of 223 firmware tests passed. Seven additional FAT and GPT tests skipped because the offline host lacked part of the toolchain. All 47 controller tests passed. |

**Limits and errors**

* **Pairing.** The virtual console reported `LAN READY` and produced a display code. The client failed before obtaining the expected SSH host record. The original test did not retain the client error. The server, connection handler, key generator and live telemetry executables match SQ 11. The changed snapshot script extracted from SQ 12 passed a separate Windows shell test with seven counters, two score markers and both report hashes. That test substituted Linux permissions, locking and byte formatting. It cannot establish that a live connection works. The guest now checks the snapshot separately before pairing, and [the client](../scripts/device/sq_connect.py) classifies common failures without printing the peer's text.
* **SNES Motion.** The optional `--motion` SD run reached a clean first shutdown. The GB, GBC and NES saves matched position 14. The SNES save failed the combined length and header check. The first run did not record the actual bytes, and boot two did not run. The check now reports missing files, lengths and the first four test bytes. Keep the original [panels](SQ-TEST.md#test-from-the-controller) for the memory comparison. The [physical SQ](SQ-HARDWARE.md#sq-12-second-cold-boot-and-movement) displayed FIRST and reached 14 after two Right+A presses. Reopening restored AGAIN at 14. The real and simulated input timings differ.
* **Separate controller and ARM frame tests.** The additional virtual joystick job could not compile its helper. The optional standalone ARM Motion job was skipped. This Ubuntu environment lacked `arm-linux-gnueabihf-gcc`. These are distinct from the successful prebuilt pad exercises.
* **SQ 08 comparison.** The older read-only mount reported zero writes in all six phases from registration through archive for the small test on FAT16 and FAT32. Its 32 MiB copy matched on FAT16, then the replacement virtual device failed to appear before timeout. No large FAT32 comparison was obtained for SQ 08. Even the older implementation can pass these virtual write checks. The [physical counts](SQ-HARDWARE.md#sq-08-on-the-replacement-card) remain unexplained.

### Separate controller tests

[SQ Motion](SQ-TEST.md#test-from-the-controller) adds controller input and saved positions to the GB, GBC, NES and SNES checks. It stays outside the six comparison files. The original panel hashes are pinned in [the tests](../tests/test_sq_patterns.py). The [new programs](../scripts/build/sq_motion.py) read the [Game Boy directional keys](https://mgba-emu.github.io/gbdoc/), [NES controller 1](https://www.nesdev.org/wiki/Controller_reading) and [SNES automatic controller data](https://snes.nesdev.org/wiki/Standard_controller).

The [test host](../tests/arm/sq_panel.c) ran native Windows builds of the pinned cores. [The input suite](../tests/check_motion.py) with `--stress` passed 66 launches per system. It covers every rail position, reversals, endpoints, two 3,600-frame sequences, three damaged or unrelated headers and five starting phases of the Right+A pattern followed by a neutral reload. Each check compared all final pixels and the 8 KiB save's length and header. This native test supplies input directly to the core. The SD test above uses the virtual pad through RetroArch.

For a short suite against the cores extracted from a trusted SQ 12 image, add `--motion` to `tests/smoke_arm.py`. For the two-boot controller test use `tests/smoke_sd.py` with `--pad` and `--motion` on a simulated card. Physical controller and display timing require the SQ.

### Repeat the virtual Motion timing comparison

With the same trusted image, virtual kernel, modules and pad, run the [SD test](../tests/smoke_sd.py) once with `--pad "$pad" --motion` and again with `--pad "$pad" --motion --pace-motion`. Both use a fresh simulated SD card and check the same four saves after each unmount. The second command sets `fastforward_ratio = "1.0"` only in a temporary copy of the guest's Motion configuration. The pinned RetroArch 1.16.0 run loop uses this setting to limit core execution even when audio and video are disabled. The original control run remains unpaced. Neither command changes the release or the console.

The [virtual pad](../tests/arm/sd_pad.c) repeats 50 ms of neutral and 200 ms of Right+A. Each game gets 512 frames on boot one and 40 neutral frames on boot two. The guest prints each process's start and end times from `/proc/uptime` and checks that the pad process still exists. The [host check](../tests/check_motion.py) rejects missing, duplicated, reordered or implausibly short paced runs. The durations include loading and shutdown. They cannot measure display frame rate.

Windows tests verified both configuration paths for both boots using a stub frontend and clock. In a separate native SNES check, five starting phases at three frames per pad event all reached 14. Deliberately delaying the first Right+A until only 52 of 512 input frames remained instead saved 13, with a matching final frame. That shows why timing is worth checking. The initial failed ARM run did not record its input times.

### December 16 follow-up on the original SQ 12 image

With the project ARM toolchain selected explicitly, seven of nine offline jobs completed successfully. The combined checkout passed 233 firmware tests with seven skips and all 54 controller tests. The virtual joystick completed 13 presses and 13 releases without an input error. The separate direct-core run restored SQ Path saves across three GBA cores and passed ten movement checks per system for GB, GBC, NES and SNES.

The unpaced SD run left the SNES test marker at 0 instead of 14. The paced comparison restored all four markers at 14 on both boots and verified eight reports. This one comparison makes timing a plausible explanation. It does not establish a fix in the emulator. Virtual SSH pairing still stopped before receiving the host key. Read the [physical network observations](SQ-HARDWARE.md#sq-12-without-ethernet) separately.

The optional SNES memory patch completed both ARM lifecycle checks. It remains a bench experiment outside the tested release binaries. All of these results predate the project split. They cannot certify a rebuild from the three new checkouts.

### Use the SDK compiler for offline tests

If an x86-64 Linux test host has `qemu-arm` and the other test dependencies but lacks `arm-linux-gnueabihf-gcc` on PATH, the [test launcher](../tests/with_sq_compiler.py) can use the trusted Linaro 6.3.1 checkout under `prebuilts/gcc/linux-x86/arm`. Use a Linux temporary directory that supports executable files and symbolic links. This requires no system install.

```sh
python3 -IB tests/with_sq_compiler.py probe
python3 -IB tests/with_sq_compiler.py snes -v
python3 -IB tests/with_sq_compiler.py arm "$img" --motion
python3 -IB tests/with_sq_compiler.py input "$img" --kernel "$kernel" --modules "$hid_modules"
```

Use the same trusted image and matching virtual kernel and HID modules as in the regular tests. Each invocation first compiles and runs one static and one dynamic Cortex-A7 probe. The launcher keeps the SDK files in place, creates temporary links to the actual target libraries and uses a private compiler path for the specified test. It leaves the current shell's PATH and the firmware build unchanged.

On this Windows checkout, 81 links in the toolchain appeared as plain text. The [host tests](../tests/test_sq_compiler.py) checked the library aliases and GNU linker scripts. Real symlink creation and the Linux compiler probe are pending.

## SQ 11 validation

The [first hardware run](SQ-HARDWARE.md#first-boot-and-automatic-expansion) used the Universal edition. Both images below are 286,720,000-byte raw disk images built on December 15. Keep SQ 10 available as the known working card and as the pinned frontend and core input for repacks.

| Edition | Image | SHA-256 |
| --- | --- | --- |
| Universal | `release_output/sq-11/RetroN-SQ-Universal-11-Ethernet.img` | `3cdb8bd7a18975c413099b0ef44815fff8e5bdaeb148fbf2d138e2ec14c6cc83` |
| Standard | `release_output/usb-ethernet/RetroN-SQ-Standard-11-Ethernet.img` | `af2f4ca93c65995c37321ba58add488bccf537ca9cab5e0ad80054c00c7ec6ea` |

**Clock and diagnostics.** [S21](../cfw/overlay/etc/init.d/S21mountall.sh) records the initial kernel clock and RTC registration before mounting userdata. A clock in 1970 can advance to a bounded timestamp from the packed `/etc/sq-build`. After verifying the userdata mount, [sq-clock](../cfw/overlay/usr/bin/sq-clock) checks the preceding boot number, report header, terminator and regular-file metadata. It can advance time past the newest qualifying report. It never moves time backward, sets the RTC or contacts a time server. A failure leaves the launcher usable. The estimate cannot account for time without power. Test calendar-driven behavior separately. The existing [diagnostic status command](SQ-ETHERNET.md) reports the clock source, memory and available frequency samples without changing the SSH command list.

**Storage.** The Windows installer's [compact option](FLASHING-GUIDE.md#let-the-sq-prepare-roms) verifies a matching Universal manifest, preserves the small disk image and checks the physical tail and any additional FAT setup area. Without `-ProvisionOnConsole`, Windows still expands the card and formats ROMS. The [read-only reader](../scripts/device/read_sq_reports.py) can cross-check the SQ's stored first-boot result against the actual card using `--check-expansion CARD_BYTES`. Existing report exports remain available if this optional check fails. On the first physical boot, the stored result and all readbacks agreed. This is one reader and card capacity.

**Release checks.** The SDK passed all 199 Python tests, including negative cases for the Universal manifest and the first-boot readback. Windows PowerShell 5.1 and PowerShell 7 each passed 47 wrapper checks, 68 flash guards, 71 Universal installer cases and 58 Standard installer cases. Standard correctly rejected console setup. Both images passed the 13 corruption checks and the ARM smoke tests. ShellCheck found no warnings in the changed runtime shell scripts. Its informational SC2015 message applies to the existing snapshot cleanup path, which intentionally runs on any failed step.

Nine of the 199 tests cover [timed PC measurements](SQ-ETHERNET.md#measure-a-running-core). A separate replay of the 25 SQ 10 status snapshots identified all 19 samples with a running core and rejected the six inactive samples. The PC command uses the existing diagnostic connection. It leaves both images unchanged.

On the final Universal build, two virtual ARM SD boots per case exercised a raw card, relocated compact headers, an occupied tail and a PC-prepared card with History, core switching and an extension-only filename. The occupied card retained its original bytes and used local storage. The PC-prepared card skipped setup. The virtual reader exercised FAT16, FAT32, disconnect, device-name reuse and reconnect with zero backing writes. Separate guest checks covered SSH diagnostics, the link and a nested hub without an upstream route. The [physical SQ 10 movement comparison](SQ-HARDWARE.md#sq-10-longer-gameplay-check) used the same frontend and cores.

To regenerate the adjacent test folder from a verified Hardware or Universal image, select a **new** destination. Both guest USB tests now read the checked original game directly from the image. No neighboring game files are needed.

```powershell
$image = '.\release_output\sq-11\RetroN-SQ-Universal-11-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly -ProvisionOnConsole
.\tests\test_installer.ps1 -ImagePath $image
python -IB scripts\device\sq_bench_roms.py $image .\Roms-verify
```

## SQ 10 validation

The December 15 images are raw disks of 286,720,000 bytes each. Choose Universal explicitly for the bench procedure. Standard keeps the stock frontend and remains the default Windows installer selection.

| Edition | Image | SHA-256 |
| --- | --- | --- |
| Universal | `release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img` | `9968f6e64c4bd59fd59abf6a7837b4d43d051cc958d9342faac550e1ed4b2b74` |
| Standard | `release_output/usb-ethernet/RetroN-SQ-Standard-10-Ethernet.img` | `9c0c1dbdeab38ceba3cc2fdf0c105fdaa97bdf6783ff083f7191b41a1ad5da6a` |

**Display.** Three consecutive connector enumerations reported zero modes before the SQ 09 video driver failed. The network state at that point does not identify a cause. The [third frontend patch](../buildroot/board/hyperkin/retron_sq/patches/retroarch/0003-retry-transient-sq-hdmi-mode-loss.patch) checks for the SQ's single HDMI-A output and single display controller. It releases each unusable result and asks the kernel for a fresh one after 100 ms. A single selection permits at most ten waits. RetroArch may try multiple devices. An already usable output takes no extra wait. The driver never invents a mode.

**Regression check.** The [test fixture](../tests/arm/sq_drm_test.c) runs the pinned RetroArch source. Unpatched code fails the initial cold route with return code 42. With only the cold route patch it fails the delayed-mode case with code 43. The additional patch passed native and Cortex-A7 tests for recovery, a disappearing result, missing mode data, persistent disconnect, changed connector type, multiple outputs, explicit monitor selection and release of each connector.

**Diagnostics.** The report viewer correlates a zero-mode result with a failed KMS startup within one report and one video initialization. It reports completed retries separately. A current SSH status snapshot includes `flag recovery.log` when the supervisor has tried recovery, even if the primary menu is back. It checks the frontend process start time before identifying the core. Only the fixed flag is published with status.

**Test files.** SQ Check and SQ Path are built in. The optional [SQ Panels](../scripts/build/sq_patterns.py) generate four small original programs for GB, GBC, NES and SNES. Keep these on the system card only. The [ARM test](../tests/smoke_arm.py) compares each native display frame against the two expected panels, checks the battery marker through the frontend and passes a shared SQ Path save through mGBA, gpSP, VBA-M and mGBA again.

**Build and extraction.** A fresh, offline Buildroot output compiled the patched frontend and four additional cores. The pinned Snes9x 2005 archive was restored to `buildroot/dl` after checking the project's SHA-256. Universal, Hardware and the explicit no-network comparison had byte-identical frontend and core selections. Standard kept 1.7.4. All four contained the verified SQ Unleashed artwork, stock kernel and matching loop module. The networked editions included all 13 modules and both bench USB aliases. The normal images contain no personal pairing files.

**Checks completed on the PC.** The full Linux SDK passed 175 tests, including five new checks for diagnostic saves, two for the clock warning and two for RESET snapshots. The controller passed 47 Linux checks. Windows PowerShell 5.1 and PowerShell 7 each passed 47 build wrapper checks, 68 flash safeguards and 57 simulated Universal installs. The Universal ARM run verified the 720p and 576-line splash, recovery frontend, all six cores, SQ Check, shared GBA save path, eight panel frames and four panel saves. The Standard ARM run verified the same logo and its three cores. Both image validators rejected all 13 damaged copies.

**Save readback.** The [local viewer](../scripts/device/review_sq_reports.py) checks the fixed diagnostic filenames in a card export with `--test-saves`. It read seven earlier backups from SQ 02 through SQ 09, including the SQ 09 state with 12 controls and marker 001, the later marker 002 and score 06. The tests cover compressed and raw states, limits on decompression, unrelated files, altered checksums and malformed records. The directory symlink case ran on Linux. Windows skipped that case because the host did not permit symlink creation.

**Storage and USB.** Four virtual media layouts completed two boots each. The installed FAT filesystem remained unchanged through History, core switching and the untitled archive test. The occupied-tail fixture stayed on local storage. Compact and relocated layouts passed provisioning. Each pair produced eight verified reports. A writable virtual reader returned under a different device name with FAT32 after the initial FAT16 test. Both read-only loop paths rejected a write and the backing counters stayed at zero. The virtual pad reported 13 presses, 13 releases and no errors.

**Network.** Standard and Universal both booted in the test guest without a remote listener when unenrolled. A paired Universal guest confirmed the host display, restricted SSH commands, report export and test saves. When a recovery was simulated, the PC received STARTED, RECOVERY and RELEASED. The SSH snapshot showed the fixed flag and kept the recovery log text private. Controller holds, TCP, unplug, reconnect and cleanup passed.

All four single and nested hub combinations passed on the regular and local-only test networks. mGBA ran before disconnection, gpSP ran offline and mGBA reloaded the same test save after reconnection. See the [two physical boots](SQ-HARDWARE.md#sq-10-on-the-replacement-card) for HDMI, offline play, save restoration and shutdown.

**Clock.** History displayed January 1, 1970. The [SQ 10 card and kernel check](SQ-HARDWARE.md#where-the-clock-check-stopped) found the same date in all eight play logs. The PC reader now warns when either nonzero ext2 mount or write timestamp is in 1970. The warning appeared on nine earlier captures, including clean volumes. Order backups by PC capture time and compare save contents. A future clock fix should confirm the board's time source, keep offline startup independent of network time and test clock-dependent saves on disposable data. The diagnostic SSH interface remains unchanged.

## SQ 09 validation

| Edition | Image | SHA-256 |
| --- | --- | --- |
| Universal | `release_output/sq-09/RetroN-SQ-Universal-09-Ethernet.img` | `33354ea6b24f98c049ef98393bc2f8e115564b91e8bea797c49254ac02bd8457` |
| Standard | `release_output/usb-ethernet/RetroN-SQ-Standard-09-Ethernet.img` | `a041e111ba0fa03e41bd6e04552b59ac11bddbbea8c0c064ea0cdd3d6261f8f0` |

Each image is a 286,720,000-byte raw disk. Use [the procedure for a spare card](SQ-TEST.md) and select Universal explicitly. The default Windows installer selects Standard. The recovery set from SQ 08 contains a clean ext2 partition, both partition tables, the matching original image reference, all 25 FAT entries, and 14 verified reports. See the [physical comparison](SQ-HARDWARE.md#sq-08-powered-off-readback).

- **Reader isolation.** The original kernel is unchanged. The full SDK builds a matching `loop.ko` from the pinned kernel tree even for the explicit comparison without Ethernet. The image loads it only when required. The storage script checks the BTE interface, original device path, partition and whole-disk counters. Only a verified read-only `/dev/loop0` mapping is eligible for the FAT mount. It never falls back to a raw FAT mount. A failed verification or release gives `CART CHECK`.
- **Virtual reader.** The [stock-kernel USB test](../tests/smoke_reader.py) runs the packaged udev rules. The two writable snapshots use the observed BTE geometry of 243,712 sectors with a 161,792-sector partition starting at sector 2,048. The first uses FAT16 and the second uses FAT32. A different virtual device took the old name after unplug. The reader returned as `sdc1` instead of `sdb1`. Both copies, direct-play handoff and cleanup worked. Both deliberate test writes through the loop failed. The backing disk and partition counters stayed at zero. No deliberate write test belongs on a physical cartridge.
- **Limits of the simulation.** In a separate comparison, each version archived SQ Path from freshly generated FAT16 and FAT32 media, both with and without udev. All eight cases reported zero writes, including SQ 08. The physical reader uses different electronics, firmware, USB descriptors and filesystem contents. The cause of the physical SQ 08 counts remains open.
- **Packaging and playback.** Extracted Standard, Hardware, Universal and offline comparison images included the reader module, corresponding startup scripts and the SQ Unleashed artwork. Networked images included both bench driver aliases. The public releases contain no personal enrollment files. The ARM checks covered both logo resolutions, all six cores, save files, 13 press and release pairs and 13 rejected corruption fixtures.
- **Network.** The stock kernel in a virtual guest passed DHCP, unplug, reconnect, opt-in restricted SSH, host-code verification and report export. The four combinations of one or two hubs with a normal route or local-only networking each passed disconnect, play and recovery. See the [Ethernet tests](SQ-ETHERNET.md) and the [reproduction commands](#reproduce-the-hardware-checks).

- **Regression tests.** All 158 Linux firmware tests passed in the full SDK with the ARM emulator, including large offsets. All 47 Linux controller tests passed. Windows ran 40 controller tests and skipped seven that require Linux. Windows PowerShell and PowerShell 7 each passed 47 build checks, 68 flash guards and 57 simulated installer scenarios. Both the Standard default and an explicit Universal file passed validation and installer simulation.
- **Card layouts.** Each of the four virtual cards completed two boots with eight verified reports. The installed card kept its FAT data through History, core switching and an untitled backup. The occupied-tail card preserved the existing bytes and stayed on local storage. A relocated-layout run timed out after the guest's clean Quit message during concurrent testing. All alternate layouts passed on rerun with the same image and timeout. The approved [physical SQ 09 install](SQ-HARDWARE.md#sq-09-on-the-replacement-card) passed both readbacks.

## Later milestone for libraries and drivers

Ryan requested this as a later stage on December 14, 2026. First establish a physical baseline for network access, controller input, saves, reader recovery and clean shutdown. Preserve the confirmed image and recovery set. The goal is to identify the newest compatible components and measure which ones add useful features or improve performance.

1. Record the working baseline on the same SQ, monitor and spare card. Capture per-core game speed and frame times, startup time, audio interruptions, controller latency, memory use and USB throughput. Include a warm run and a repeat cold boot.
2. Inventory the actual ARM hard-float loader, libc and symbol versions needed by each core, RetroArch, the proprietary Mali stack and diagnostic programs. Check current upstream releases and their support requirements when the experiment begins. Try isolated runtimes for individual tools first. A high version number alone does not demonstrate compatibility.
3. Compare one change per candidate. Keep the original boot chain and device tree for userspace comparisons. Test individual driver updates against the exact kernel configuration and exports first. Treat a new kernel, GPU stack or system loader as a separate boot experiment with its own rollback image.
4. Use the same ROMs, known input sequences and saves for the ARM and physical comparisons. Repeat HDMI cold start, stereo, Quick Menu, mGBA to gpSP, state reload, USB hotplug, delayed cartridge backup, RESET and normal Quit. Check for SD errors and read back the saved data. Document the fastest stable configuration and any remaining compatibility limits before changing release defaults.

SQ 07 through SQ 10 keep the stock ABI. Dropbear is a new diagnostic application. Its build resolves the toolchain's newer fcntl dependency against the stock ARM libc, libutil and loader.

## SQ 08 validation

Keep `release_output/sq-08/RetroN-SQ-Universal-08-Ethernet.img` for cartridge-free comparison and recovery. SHA-256 is `e1826ad9ca22405e7a71a1db5cf55b9ac6171de8e7558c0a6a2bf942f43daba4`. The 286,720,000-byte Standard image is `release_output/usb-ethernet/RetroN-SQ-Standard-08-Ethernet.img` with SHA-256 `d367d390b021fead5aa2d2fac70d96d1248fe56df18a91ac559d5236897c15f6`. Verify the image you selected. Older releases remain available in their original paths.

The [SQ 07 reports](SQ-HARDWARE.md#sq-07-with-the-plugable-adapter) showed an old cartridge filesystem still mounted after the USB reader returned with a different device number. The repair keeps the original internal-port checks. It binds each new read-only mount to its mount ID and device number, verifies its visibility, and releases it after an archive, a local launch decision or an error. A direct launch hands ownership to the frontend supervisor until exit. Pre-existing mounts stay untouched. Failed cleanup produces `CART CHECK`. The report viewer distinguishes past backups from later failures and an earlier EXIT from a final Quit. The kernel partition counters describe only the current enumeration.

- All 153 Linux tests passed. Both Windows shells passed 46 build checks, 68 flash guards and 57 installer scenarios for each published edition tested. Thirteen damaged image fixtures were rejected. The ARM tests exercised both splash sizes, the menu, all six emulator cores and 13 controller press and release pairs.
- Extracted Standard, Hardware and Universal images matched the expected startup scripts, SQ Unleashed artwork, all 13 Ethernet modules and the two bench adapter IDs. The explicit offline Universal comparison omitted networking. Published images contained no personal enrollment files.
- The installed, compact, relocated and occupied-tail virtual cards each completed two boots with eight verified reports. Tests covered preservation of installed FAT data, History, core switching, state persistence, the extension-only reader file and guarded unmount. The occupied tail was preserved.
- The packaged kernel ran on a different virtual board. Key-only SSH, checked report export, live status, disconnect and reconnect passed. The [mixed USB tests](SQ-USB-HUBS.md) passed with one and two hubs both with and without a default route. The [reader replay](../tests/smoke_reader.py) exercised a virtual USB disconnect and a different device taking the original name. The returning reader was copied successfully under its new name.
- On the replacement card the SQ 07 recovery data matched immediately before the approved install. The SQ 08 installer and independent readback verified both GPTs, the full system through userdata, both diagnostic files and the two public enrollment files. See the [physical record](SQ-HARDWARE.md#sq-08-on-the-replacement-card).

## SQ 07 validation

The Universal release is `release_output/sq-07/RetroN-SQ-Universal-07-Ethernet.img`, 286,720,000 bytes. SHA-256 is `6929da37b375600d4bae6ae5aa53493f0565cfa9fcd2228dc70703a37cf22bfc`. See the [bus and SSH tests](SQ-ETHERNET.md) and [physical record](SQ-HARDWARE.md).

- **Rebuilds.** Standard, Hardware and Universal each built with Ethernet by default. A separate Universal repack opted out. The normal Hardware and Universal repacks now use the pinned SQ 06 frontend. New builds keep the verified SQ Unleashed art, compatible HDMI output, three-second logo target, History fix and gpSP interpreter. The Standard edition keeps its stock frontend.
- **Linux and Windows.** All 142 Linux cases passed, including display, explicit button holds, snapshot parsing and report export. The Windows wrapper, flash guards and simulated installer passed 46, 68 and 57 checks respectively under each of Windows PowerShell 5.1 and PowerShell 7. The final raw image passed all 13 corruption checks, ARM menu and six-core save tests and all 13 press/release pairs in the virtual USB test.
- **Virtual boots.** Two boots each covered the installed FAT layout, compact media, relocated headers and an occupied tail. The occupied-tail test preserved the card. The installed test exercised History, mGBA to gpSP and the extension-only reader. The stock-kernel Ethernet test used a different virtual board with USB, DHCP, an actual SSH exchange, checked report export and clean exit.
- **Installation.** The verified SQ 05 replacement recovery set matched the card just before the write. SQ 07 passed the installer and direct comparison of both GPTs, bytes 17,408 through 218,103,807, both test files and the two public enrollment files. The PC holds the private key separately. Keep the card-specific evidence and all reports out of releases.

- **Physical offline run.** All 12 inputs, state restore, three database lists, History navigation, two mGBA to gpSP transitions and the late loader passed on the [physical SQ](SQ-HARDWARE.md#sq-07-offline-run). SQ Path reached score 05.
- **Physical Ethernet run.** The [Plugable adapter](SQ-HARDWARE.md#sq-07-with-the-plugable-adapter) and Makerdiary worked together. The six SSH reports matched the system card. The reader reappeared under a different name before RESET, exposing the stale mount addressed in SQ 08. The verified backup contains marker 003, score 05, the state and the known 32 MiB loader.

## Recovery after the first SQ 05 card

The first card became unreadable in two PC readers after the physical run. The console could no longer boot it. The run's camera evidence and verified installation record remain available. Its shutdown state is unknown. See the [bench record](SQ-HARDWARE.md) for details.

- **Replacement run.** The same SQ 05 image on the new card produced five reports, a 32 MiB loader backup, marker 001 and score 02. The PC verified the full logical userdata backup, normal exit, clean ext2 state and contents before SQ 07 installation. The first card's failure remains unexplained.
- **Recovery copy.** The [read-only export tool](SQ-TEST.md#recover-reports-and-backups-on-windows) reports the ext2 state and optionally saves a checksummed logical userdata volume with `--with-userdata`. A replay from the SQ 04 GPT and compressed userdata produced identical reports, kernel copy, progress files and 157,286,400-byte userdata digest. The tool reported an unconfirmed clean unmount and refused to overwrite that export. A scan of 45 verified reports from earlier runs found no system SD I/O or controller errors. After adding these checks the Linux suite passed 132 tests.
- **Windows installer.** After the original single FAT32 partition on the replacement card was cleared, Windows initialized a fresh empty MBR. The installer stopped before writing firmware. The new MBR path checks the original partition style, nonzero disk signature, two independent partition counts and stable post-clear identity. It reads sector zero on the exclusive handle before the first write. A truncated or mismatched sector, changed identity or occupied partition entry aborts the install. An already empty MBR can resume without another clear. Windows PowerShell 5.1 and PowerShell 7 each passed 57 simulated installer scenarios and 68 guard checks. PowerShell 7 also passed the full 320 MiB file-backed write.
- **Release paths.** Standard, Hardware and Universal were each packaged with the 05 and 06 frontend selections. Each image passed the checksum and packed logo checks. The pinned runtime kept the 05 label. Source builds carried the new menu marker and 06 label. The scratch builds were discarded after verification.

## SQ 06 source-build preview

The separate image `release_output/sq-06/RetroN-SQ-Universal-06.img` has SHA-256 `33db156532b3c2cf671bd70e656d718aa690b1a8ea24e2a972603ea482909c15`. It is a 286,720,000-byte raw image. SQ 05 remains the physical comparison build. The following SQ 06 results are from software tests.

- **History.** On the console running SQ 05, Run from History could leave Quick Menu on Resume with no response to Down. The ARM guest reproduced this for SQ Check and gpSP. The SQ 05 test failed to close the game with Down, Down, A. An extra A first restored navigation. A [RetroArch patch](../buildroot/board/hyperkin/retron_sq/patches/retroarch/0002-queue-quick-menu-after-playlist-run.patch) now queues the Quick Menu after a successful dynamic playlist launch. The test requires the playlist event, save and unload in that order before terminating the process. SQ Check passed when only the frontend changed. The published SQ 06 image passed the full sequence through SQ Check, mGBA, gpSP and gpSP from History.
- **Build identity.** The pinned SQ 02 runtime still produces an SQ 05 repack. A source build checks for both the HDMI and History changes, labels the reports 06 and keeps Hardware and Universal filenames distinct from 05. Old SDK outputs missing either marker stop before packaging. The SQ 06 frontend digest is `173b2946fa162366805edb1399f0db3b13baf8bd47558234d72cedb25824e152`. Of the other 56 ARM objects, 52 matched SQ 05 exactly. The four rebuilt cores matched after removing debug information and the build ID from temporary copies. The original executables were retained in the image.
- **Packed image.** Both sizes in the framebuffer test showed the expected logo pixels. Independent extraction matched the project artwork, boot timer, storage and reader scripts. All six emulator cores passed. The corruption test rejected 13 damaged inputs. The guest saw 13 controller presses, 13 releases and zero errors. The Linux suite passed 128 tests.
- **Virtual cards.** Four layouts each completed two boots, eight verified reports, save restoration and clean Quit with a service restart. These included an installer layout with the `.gba` fixture and History launch, relocated compact GPT, occupied tail and blank compact card. The occupied tail retained its contents. The installer volume stayed byte-identical. A second run on the published image checked the exact playlist event and the order of the save and unload. The guest uses its own kernel and simulated audio and video devices.

## SQ 05 validation

The previous Universal image was `release_output/sq-05/RetroN-SQ-Universal-05.img`. SHA-256 is `f4f4846b8fafcf2b3734637d3164ef16d4536bc57d72832b1e38b0040e04a7fc`. See [repeatable checks](#reproduce-the-hardware-checks) and the [physical record](SQ-HARDWARE.md).

- **Logo timing.** A successful draw leaves a one-use uptime marker. The launcher counts the storage, audio and cartridge work toward three seconds. When it had to enable HDMI, it budgets another two seconds for display sync. Extra sleep is capped at three seconds. An absent display, failed draw, expired timer or RESET adds no delay. START describes the draw and READY records the requested hold. Only a monitor observation establishes visible time.
- **Reader.** SQ 04 showed `.gba` in the file browser but the shell's ordinary glob skipped it. The new scan adds exactly the three extension-only GB family names, case-insensitive, at the existing depths. Empty entries are logged. Untitled backups must pass size, header and copy checks and are kept out of automatic launch and save import. The exact Boot1 loader digest retains its own status. Ordinary hidden files remain excluded.
- **Filename test.** On two virtual boots, `--installed --untitled` provided the original SQ Path test bytes as `.gba` on read-only FAT32. The real ARM scan and archive code accepted both a new and an existing copy. Neither probe returned a launch path. Both the named and untitled ext2 copies matched the original bytes, and the entire FAT volume retained its hash. This fixture substitutes checked virtual SD partition 6 for reader discovery. Physical SQ 05 saw a named Boot1 file instead.
- **Build checks.** 117 Linux tests passed. The packed ARM shell selected a literal `.gba` while ignoring another hidden file. Standard, Hardware and Universal contained the same verified 720p artwork, boot hook, launcher and reader scripts. The packed viewer rendered the expected pixels at both simulated resolutions. All six emulator cores passed the Universal ARM checks. The verifier rejected 13 corrupted fixtures.
- **Storage and input.** The installed-layout ARM guest used a virtual controller to open SQ Check, then mGBA and gpSP. Both boots preserved the full FAT partition, the marker, progress and eight verified reports. The timer took 3.02 and 3.03 seconds in the isolated timing test. Both boots passed the guarded unmount and restart check. Windows PowerShell and PowerShell 7 each passed 31 build checks, 68 flash checks, 46 installer scenarios and validation of the actual release. A verified SQ 04 backup preceded the authorized install. Both card GPTs, all system bytes through userdata and the two copied tests passed independent readback.
- **Additional checks.** Four separate ARM fixtures each completed two boots and eight verified reports. These covered an installer-prepared card, the relocated compact layout, occupied tail and blank compact card. The occupied tail kept its data and used local storage on both boots. The FAT32 checks passed at 4 and 64 GiB. The ARM input test recorded 13 presses and 13 releases with zero errors. All 41 controller tests passed with WSL Python 3.14. Windows ran 34 and skipped seven native tests. The packaging SDK's Python 3.8 cannot parse the controller tests. Use a current host Python for those tests.

## SQ 04 validation

The image `release_output/sq-04/RetroN-SQ-Universal-04.img` has SHA-256 `7f2685ef85b8ad20c9b9c803d46fbce2e2d0bee05ecde2359f52ae4123f8b5ba`.

The boot hook draws [SQ Unleashed](../cfw/overlay/etc/sq-unleashed.png) once using the stock framebuffer viewer. The shared installer includes it in all three editions. The builder checks the artwork, hook and dependencies in the packed filesystem. The operator saw it briefly on a cold boot. RESET now publishes the full probe result atomically and writes a separate report after starting the replacement frontend. A normal Quit can release the checked ext2 mount after report and save sync. This path skips busy, failed and interrupted sessions. Four virtual layouts passed two boots each. On the physical card a second brief boot made the final unmount result inconclusive.

## SQ 03 validation

The image `release_output/sq-03/RetroN-SQ-Universal-03.img` has SHA-256 `3307e24146eec448d0994691a10af0b201f94167b47bb46bfc0d6b3e36c4a2a2`. A separate earlier art preview has a different digest despite the same filename.

Two SQ 02 runs ended with status 139 when switching from mGBA to gpSP. With gpSP dynamic recompilation off, the switch worked twice on the same card. SQ 03 made this the default, selected mGBA for GBA cartridges and corrected A/B remaps in gpSP and Gambatte. It keeps bounded frontend logs and permits one fresh menu after a qualifying core crash. It also lengthens the diagnostic tones and probes the late internal dumper without interrupting a running game. A verified Boot1 loader stays local for inspection. On physical hardware the switch worked twice again, the operator heard left and right separately, and the delayed backup finished with the game still running.

## SQ 02 validation

The [SQ 01 reports](SQ-HARDWARE.md) recorded two boots with connected HDMI, failed DRM encoder selection and zero frames. They also showed that partition 6 was still compact despite GPT headers referring to the physical end of the card. These were separate failures. The release at `release_output/sq-02/RetroN-SQ-Universal-02.img` has SHA-256 `9209d15322b2269923765c70590398f7e8abf75d5d739e3e5dda09082ae1f297`.

- **Display.** The [RetroArch patch](../buildroot/board/hyperkin/retron_sq/patches/retroarch/0001-select-compatible-sq-hdmi-controller.patch) handles an unassigned encoder on the single HDMI output and checks the possible CRTC mask. A compiled fixture reproduced the failure in the pinned 1.16.0 source and passed after patching, including ARM execution. The launcher retains the failure report and tries the stock 1.7.4 menu once on the observed startup error. An ordinary quit does not trigger recovery.
- **Storage.** The first-boot tool and read-only report reader recognize the specific intermediate layout described in the [bench procedure](SQ-TEST.md#what-first-boot-can-change). The test suite checks the captured GPT hashes and rejects changes to the expected copies. SQ 01 reproduced the setup refusal in an ARM guest. SQ 02 expanded the matching virtual card, mounted FAT32 read-only and passed the next boot. A second two-boot run preserved a nonblank tail and used local storage.
- **Build and testing.** A fresh SDK build and an offline repack agreed on 54 ARM object hashes. The patched frontend SHA-256 is `fe7815331a91b2a4593abf696ddd2bf7c46985182a7fd150182b815c954f1d3b`. The Linux suite passed 86 tests. The damaged-image check rejected all 13 fixtures. Both menu executables and six emulator cores passed headless ARM checks. The virtual USB run reported 13 presses and 13 releases with zero errors. Across four virtual card layouts, mGBA scored 1 in SQ Path, gpSP restored it on the next boot, and the diagnostic marker persisted. The guest uses its own Linux kernel and null video and audio.
- **Report review.** The Windows and Linux [viewer](../scripts/device/review_sq_reports.py) checks the exported manifest and separates boots even when older phases remain in a rotating slot. Four tests cover incomplete boots, failure and recovery, restricted output and corrupt or ambiguous exports. The original eight reports were rechecked against the compressed userdata backup. The saved kernel and its four extracted files matched the pinned digests.
- **Windows.** Both PowerShell versions passed 31 wrapper checks, 68 flash checks and 46 installer scenarios. PowerShell 7 also verified a 320 MiB file-backed layout. The physical reader initially returned an empty GPT after `Clear-Disk`. The installer stopped. It now requires a valid disk GUID and two independent zero partition counts to accept that state, with the existing target checks still in force. The retry wrote the approved 15.6 GB card and verified both GPTs, bytes 17,408 through 218,103,807 inclusive and both test files on FAT32. That card uses the Windows-prepared layout. It cannot demonstrate first-boot expansion on physical media.

The `--installed` ARM run used a separate 2 GiB virtual card with the installer GPT layout, an mtools FAT32 volume and copies of the two tests. Both boots mounted it read-only without creating `.sq-attempt`. SHA-256 of the entire sixth partition stayed unchanged. Both programs passed, the saves persisted and the reader verified eight reports. This models a preformatted card without running Windows or passing through any physical devices.

See [reproduction steps](#reproduce-the-hardware-checks) for the current commands.

## SQ 01 validation

The December 14 hardware work builds on the earlier three-core release. The [bench procedure](SQ-TEST.md) gives the image name, checksum, first-boot limits and collection steps. [Hardware evidence](SQ-HARDWARE.md) distinguishes stock files, earlier boot logs and direct observations of the user's SQ. Historical descriptions of disabled formatting below apply to the standard edition. Only an explicit Universal build adds the one-attempt FAT32 tool.

### What passed on the host

- **Windows packaging** used the full local Docker SDK offline. The verifier checked the published 286,720,000-byte image and its sidecars, including 40 ARM objects, the stock loader, U-Boot, trust and kernel. RetroArch 1.16.0, gpSP, Gambatte, FCEUmm and Snes9x 2005 came from the pinned December 12 build. VBA-M and mGBA came from stock.
- **Offline library** imported 135 hash-checked files from the preserved booting image. RetroArch 1.16.0's LibretroDB cursor read 4,174 GB, 2,685 GBC and 3,972 GBA records from the published partition. Each emulator has an offline core information file. The two television-console cores can open games manually without those systems' databases. Database Manager on the physical SQ remains to be checked.
- **Regression checks** passed 73 Linux tests and 13 damaged-image rejection cases. Windows PowerShell 5.1 and PowerShell 7 each passed 30 wrapper checks, 68 flash guard checks and 40 simulated installer scenarios. PowerShell 7 passed a 69th flash check by writing and verifying a 320 MiB file-backed layout. The Windows report reader recovered a boot image and save from an ext2 fixture using the same stock digest. No physical disk was selected.
- **Sparse card tests** checked 1, 4, 8, 64, 128, 256 and 512 GiB plus a decimal 32 GB capacity. The GPTs matched the installer output byte for byte. `sgdisk -v`, `fsck.fat -n`, long-filename copies and the two diagnostic files passed. The ARM build also operated beyond the 32-bit file-offset range. Invalid geometry, damaged tables, linked fixtures, an initialized library and nonblank metadata were rejected unchanged.
- **ARM execution** loaded every packaged emulator, wrote and reloaded battery data and checked clean shutdown. The hardware utility passed all 12 feedback checks with stereo sample routing and state serialization, both natively under sanitizers and on an emulated Cortex-A7. The stock-runtime packaging path passed a separate ARM regression run.
- **Full-system virtual SD** booted a generic ARM Linux 5.4 test kernel on QEMU's `virt` machine with an emulated 2 GiB SD card. It used the candidate's actual ARM userspace, BusyBox, S21, partition tool, reports and kernel-copy script. The test fixture invokes the report phases directly. It bypasses the Rockchip boot chain, display stack and analog audio. No hardware was passed through.
- **Two cold boots** confirmed live partition expansion, a read-only FAT mount, all eight reports, an unchanged boot chain and root, a single verified copy of partition 3, and hash-checked archival from a known read-only FAT source. A virtual SQ controller played SQ Path in mGBA and scored 1. gpSP restored the score after the next boot. Y changed the diagnostic marker, Up was intercepted while the menu was open and X reached the diagnostic after the second Start+Select. The marker survived reboot. The guest used null audio/video drivers. A second two-boot test put a nonblank sentinel in the last physical sector. Setup declined, preserved the sentinel and compact partition, and the same gameplay checks passed from local storage.
- **Controller mapping** passed a separate virtual USB test against the published SQ 01 image. RetroArch selected the SQ profile. The test core received all 12 controls and Up+Right+A with 13 presses, 13 releases and zero errors. The [Makerdiary test](#makerdiary-usb-and-bluetooth-check) on the physical console used the earlier three-core image.

### Reproduce the hardware checks

Follow the [Ethernet preparation steps](SQ-ETHERNET.md) first. For the CLI build, add `gcc-arm-linux-gnueabihf`, `binutils-arm-linux-gnueabihf` and `libc6-dev-armhf-cross` to the standard packaging tools. The full Docker SDK used here contains these compilers. They target the console and the separate ARM7TDMI diagnostic. A fresh output directory is required. Omit `--universal` to build the Hardware edition without the partition writer.

```sh
bash scripts/build/build_release_image-v2.sh \
  --release release_output/bench-rebuild \
  --library-image archive/known-good/retron-sq-cfw-v3.8.47-BOOTS.img \
  --runtime-image release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img \
  --universal
```

The SQ 10 input supplies the SQ 11 runtime. The SQ 06 input remains available for comparisons with SQ 07 through SQ 09. To build SQ 12 from sources, replace the entire `--runtime-image` argument and its path with `--from-source`. Use a fresh output directory for each run and a fresh SDK output for frontend patches. The December 12 source-build image lacks the HDMI change.

The file tests use `gcc`, `mtools`, `dosfstools` (including `fsck.fat`), `gdisk`, `e2fsprogs` and `qemu-user`. Virtual SD tests also use `cpio` and `qemu-system-arm`. Compiling the pad and standalone ARM helpers requires `arm-linux-gnueabihf-gcc` with matching armhf libc development files. Set `ARM_ROOT` to a private extraction of Ubuntu's matching armhf `linux-image-5.4.0-216-generic` and `linux-modules-5.4.0-216-generic` packages. Set `TEST_TMP` to a private Linux temporary directory. Run as an ordinary Linux user from the repository root. Use only a trusted local build.

```sh
img=release_output/sq-12/RetroN-SQ-Universal-12-Ethernet.img
python3 -B -m unittest discover -s tests
python3 -IB tests/check_corruption.py "$img"
python3 -IB tests/check_roms.py
python3 -IB tests/smoke_arm.py "$img" --motion
# The reader test also needs dtc and uses only disposable virtual media.
python3 -IB tests/smoke_reader.py "$img"
python3 -IB tests/smoke_reader.py "$img" --scenario gb
python3 -IB tests/smoke_reader.py "$img" --scenario gbc
python3 -IB tests/smoke_reader.py "$img" --scenario max-gba
v=5.4.0-216-generic
arm-linux-gnueabihf-gcc -O2 -Wall -Wextra -Werror -static \
  tests/arm/sd_pad.c -o "$TEST_TMP/sd-pad"
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad"
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad" --motion
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad" --relocated
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad" --installed
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad" --installed --switch-cores
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --installed --untitled
python3 -IB tests/smoke_sd.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel" --pad "$TEST_TMP/sd-pad" --occupied-tail
python3 -IB controller/tests/smoke_input.py "$img" --kernel "$ARM_ROOT/boot/vmlinuz-$v" \
  --modules "$ARM_ROOT/lib/modules/$v/kernel/drivers/hid"
```

Each additional [reader scenario](../tests/smoke_reader.py) starts with one FAT16 save and returns with a different FAT32 save for the same program. The [guest](../tests/arm/sq_reader.sh) compares the cartridge bytes and the two independent archives. For GB and GBC it checks that a matching battery file can seed a new local save, then simulates local progress and checks that it survives reinsertion. For GBA it uses SQ Path with indexed padding up to 32 MiB and expects backup only. No physical cartridge dump enters the test.

In a separate Windows check the extracted SQ 12 archive, reader policy and mount script matched the project files. The extracted archive script ran under Git Bash against all three generated cases, with simulated mounts, space and sync, and `od` for the header bytes. Each case retained both battery snapshots. GB and GBC preserved newer local progress and GBA left the active save absent. This checks file handling independently of kernel and USB behavior.

The optional `--motion` switch on [the SD test](../tests/smoke_sd.py) keeps its four programs in the guest's temporary filesystem. It uses the virtual pad on boot one and leaves it neutral on boot two. After each shutdown it checks the four save tags, launch badges and positions on the virtual system card. Run the menu core switch test separately.

Run the History regression on the current candidate. SQ 10 and the older pinned SQ 06 frontend provide comparisons. Using the SQ 05 image in this command reproduces the failure.

```sh
python3 -IB tests/smoke_sd.py "$img" \
  --kernel "$ARM_ROOT/boot/vmlinuz-$v" --modules "$ARM_ROOT/lib/modules/$v/kernel" \
  --pad "$TEST_TMP/sd-pad" --installed --switch-cores --history --untitled
```

The test disks are private sparse files. There is no disk-number parameter. The optional `--pad` exercise is for the 1.16.0 hardware editions. The [controller tests](../controller/README.md) cover the original USB mapping independently. For PowerShell use `tests\test_build.ps1`, `tests\test_flash.ps1` and `tests\test_installer.ps1 -ImagePath $image`. Adding `-ImagePath $image -OutputFile <new-file.fixture>` to the flash test also checks a complete simulated write.

## Earlier review

The original review covered the release scripts, boot logs and stock partitions in the development checkout. This review covers the paths from stock inputs through image assembly, SD preparation and the booted UI. Kernel and SDK experiments are separate from the stock-kernel image.

## Findings and order of work

1. **Prevent loss of data.** The Windows flash tool accepted arbitrary images, suppressed disk failures, chose the largest partition, guessed a volume by label and could invoke a wildcard formatter in WSL. Validate a complete image before selecting hardware. Bind writes to one confirmed, eligible device, verify readback and address only its exact ROMS partition. Exercise failures with test doubles.
2. **Eliminate automatic media changes.** Disabling S05 alone left S10 repair, S21 resize and repair, S00/S99 debug mounts and stock hotplug writers reachable. Keep boot scripts on the read-only root. Require a unique writable SD p5 mount before launching, mount optional p6 read-only and avoid automatic writes to USB devices.
3. **Restore a coherent boot path.** The boot log contains a blocked `modetest` and a missing RetroArch process. Two init paths could try to launch, one by executing a file that only defines functions. The launcher forced DRM while the config forced Wayland. Give one service ownership, preserve the stock graphics stack and controller/audio assets, handle stop/reset gracefully and test with a mock emulator.
4. **Make build errors visible.** Failed configuration, compilation, staging and signing could all be ignored. The source tree was mutated, rootfs packed twice, cores lost, and partition writes unbounded. Use pristine input hashes, private Linux staging, explicit source-build selection, required validation, one pack and an audited publication step. Compare both GPTs and the bytes actually written.
5. **Align the interfaces.** The wrapper expected 268,435,456 bytes while the assembler and both local control images use 560,000 sectors of 512 bytes. The README described five partitions and FAT userdata. Unify geometry, update the build and flashing guides and add reproducible regression checks.

## Implementation and evidence

| Priority | Change | Evidence |
| --- | --- | --- |
| 1. SD preparation | The installer checks the image before device selection. It requires one eligible disk, device-specific confirmation, source separation, a consistent layout and verified readback. It formats only the identified sixth partition. | PowerShell 5.1 and 7 each passed 68 simulated checks. A further file-backed check wrote a 320 MiB layout, read it back and verified that both relocated GPTs and the original loader and partition bytes matched. |
| 2. Media ownership | S21 verifies p5 by block identity, SD type, partition name, mount flags, mount ancestry and effective mount ID. P6 and the internal cartridge interface use read-only FAT mounts. Automatic repair, expansion, cart save copying and generic USB launch hooks are disabled. | Fixtures reject absent, conflicting, overmounted, linked and incorrectly identified storage. They exercise a missing p6, ambiguous cartridges and preserved cartridge saves. Boot checks run on the staged and re-extracted filesystems. |
| 3. Launch and reset | One S50 service owns the session. The launcher and reset handler live on SquashFS. The menu uses stock-compatible display selection. Audio routing preserves the restored levels. Reset checks the process start time and caught-signal mask, sends at most one TERM and waits for exit and sync. | Mock tests cover competing starts, failed syncs, hangs, early exits, stale PIDs and capped logs. ARM tests verified both the refusal of an unhandled signal and a clean handled stop, with the test battery byte intact. |
| 4. Build and packaging | The offline builder checks six stock hashes, applies an allowlist, verifies ARM dependencies and packs once. It compares the contents, ownership, modes, links and device nodes after extraction. It checks ext2, GPTs and the written bytes. Exclusive publication protects previous builds. | Packaging passed in Ubuntu WSL and a network-disabled Docker container. Thirteen damaged copies were rejected. ABI checking rejected an optional GLIBC_2.27 core against the stock GLIBC_2.26 runtime. |
| 5. Interfaces | The shell and PowerShell entry points now agree on the 560,000-sector image. The current guides document all six entries, offline ROMS provisioning and the limits of host verification. | Both Windows shells verified the release with `-ValidateOnly` and `-WhatIf`. The [flashing guide](FLASHING-GUIDE.md) distinguishes the partition-end alignment advisories from GPT errors. |

The SD identity checks use the Windows [disk object](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/msft-disk), [partition metadata](https://learn.microsoft.com/en-us/windows-hardware/drivers/storage/msft-partition) and the [USB reader's reported media capability](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-diskdrive). Keep the reader connected, keep the selected card in place and disconnect other removable drives.

### Issues found during execution

- **Card replacement during confirmation.** A test changed the GPT disk identifier while the reader continued to report the same path, size, serial and unique ID. The earlier check allowed the simulated erase. The installer now compares the partition style, disk GUID or MBR signature, and the existing partition entries before and after confirmation. It refuses missing or inconsistent information. Identical clones and blank cards can remain indistinguishable.
- **Save location and format.** The stock frontend reloaded a core override and lost the per-content directory. Direct launches now disable automatic overrides. The source-built gpSP defaulted to its own save format. Its profile now selects frontend-managed saves. The tests run tiny purpose-written GB, GBA, NES and SNES programs in QEMU, check a byte written by each core and verify that a second byte survives the next launch. Two different GBA files share a basename.
- **Reset during startup.** In headless testing, RetroArch 1.7.4 exited on an unhandled TERM without writing battery RAM. The service now declines that stop and permits a menu exit. RetroArch 1.16.0 installed a handler and saved on TERM. The stock [DRM driver](https://raw.githubusercontent.com/libretro/RetroArch/v1.7.4/gfx/drivers_context/drm_ctx.c) installs its handler during display setup. The behavior of the specific display path on the console still needs testing.
- **SDK compatibility.** The legacy toolchain hit incompatible host language defaults, a dynamic signal-stack constant and a Make restart loop. Board-specific flags and patches handle those cases. The glibc changes adapt the upstream [dependency fix](https://sourceware.org/pipermail/glibc-cvs/2024q2/085252.html) and [MAKEFLAGS fix](https://sourceware.org/pipermail/glibc-cvs/2024q2/085251.html). Buildroot and RetroArch configuration checks now validate the generated files. The gpSP build selects the 32-bit ARM backend explicitly. Use a new SDK directory when changing packages or toolchains.
- **Experimental kernel.** The SDK target produces both compressed and uncompressed boot images. The builder stages a tracked Git archive and tracked local changes in a private Linux directory, verifies the input header link and checks the generated kernel configuration. It repairs the malformed link when processing the older snapshot. It validates the compressed boot image, embedded image ID, resource table, compiled RK3128 device tree and root partition ID. It never substitutes this kernel into the release.
- **Legacy board integration.** The RK3128 BRK01 SDK post-build hook applies the UI policy after generic package installation. A separate fixture exercises this hook twice and refuses unrelated or linked staging directories. The full legacy board system, networking, local credentials and signing are outside both firmware builds.
- **Diagnostics.** Manual profile installers share the overlay profiles and preserve differing user files. Optional monitors separate console output from bounded logs. They avoid mounting debugfs, report missing zswap counters as unavailable and distinguish simulated data from captures. A low-memory sample alone cannot establish a crash.

The loader audit adapts project work from `3418cf9f9`. The recovery branch, existing firmware files and in-progress kernel edits were preserved. The automated checks used ordinary files and isolated processes. They did not select, write or format any physical disk.

## Verified builds

These checksums identify the two local candidates produced on December 12, 2026. Both have the filename `retron_sq_cfw_v3.8.48_monolithic.img` and are 286,720,000 bytes each. Both retain the stock boot chain. Filesystem creation times, build dates and other metadata can change the hash on a rebuild.

| Directory | Frontend and included cores | Image SHA-256 |
| --- | --- | --- |
| `release_output/` | Docker packaging of stock RetroArch 1.7.4, VBA-M, mGBA and gpSP | `21bb4c01c2144e87d49e0e151209d54d4fbdc193296ce96b1a5f0882f52262df` |
| `release_output/from-source/` | WSL Buildroot compilation of RetroArch 1.16.0, gpSP, Gambatte, FCEUmm and Snes9x 2005, plus stock VBA-M and mGBA | `83b52e2fbd35d52f7869e63bad282589de9fe6c23dbbf2a5c60fcaf72b8e7edd` |

The 52 Linux tests passed in Ubuntu WSL and the offline Docker packaging image. Windows PowerShell 5.1 and PowerShell 7 each passed 25 build-wrapper checks and 68 simulated flash checks. The two candidates passed host verification in both shells. The verifier rejected 13 corruption cases per candidate and a separate incorrect expected hash. A repeat build refused to replace the existing output.

The follow-up installer test ran 40 scenarios per image in each Windows shell. It executes a byte-for-byte copy of the entry script, the real Python verifier and the production stream writer. A simulated card supplies partition data from the GPT the installer actually wrote. Test doubles handle Windows storage operations, elevation, prompts, formatting and directory creation. Cases include card changes, cancelled confirmation, stale layouts, write and flush errors, corrupted readback, delayed discovery, drive-letter reassignment, and failures in each formatter path.

An independent Linux test created regular sparse files sized for partition 6 on 4 GiB and 64 GiB cards. Both passed a FAT32 check after creating the 21 installer folders and copying a 71,680-byte file with a long name in both directions. The Linux test uses dosfstools and mtools. The Windows installer and its two formatting paths still need testing with a physical reader and spare cards.

The stock extraction check used a regular file assembled from the six verified local inputs at their documented sector offsets. It recovered every region, refused to replace an existing directory and caught a one-byte change in the final region before creating any output. This check did not read a physical stock card.

For each candidate the ARM smoke test checked the extracted ext2 partition, parsed 22 boot and helper scripts with the packaged BusyBox shell, exercised its applets, loaded the libraries, opened the headless menu and verified saves across two launches of every included core. These results do not establish board compatibility. Both build records retain `hardware_verified: false`.

## Reproducing the checks

Run from the repository root. Start with the [build instructions](../README.md). The host suite uses Python's standard library and ordinary Linux command-line utilities. Use the ARM test only on a trusted local image. It executes the included programs with an ordinary user account.

```sh
python3 -B -m unittest discover -s tests -v
image=release_output/retron_sq_cfw_v3.8.48_monolithic.img
python3 -B scripts/build/release_image.py verify "$image"
sgdisk -v "$image"
python3 -B tests/check_corruption.py "$image"
python3 -B tests/smoke_arm.py "$image"
```

The corruption check operates on a temporary copy. The smoke test needs `qemu-arm`, `fakeroot`, `unsquashfs`, `e2fsck` and `debugfs`. It uses the installed launcher, test-only storage paths and null video, audio and input drivers. Run it against the matching source revision. Repeat with the Buildroot output to exercise all six cores.

```powershell
powershell.exe -NoProfile -File .\tests\test_build.ps1
powershell.exe -NoProfile -File .\tests\test_flash.ps1
pwsh.exe -NoProfile -File .\tests\test_build.ps1
pwsh.exe -NoProfile -File .\tests\test_flash.ps1
.\scripts\flash\Flash-RetronSQ.ps1 -ValidateOnly
.\scripts\flash\Flash-RetronSQ.ps1 -WhatIf
```

The installer scenarios require a locally verified candidate. Run from the repository root in a normal Windows session. Use the same commands with the source build's path to check the other candidate.

```powershell
$image = '.\release_output\retron_sq_cfw_v3.8.48_monolithic.img'
powershell.exe -NoProfile -NonInteractive -File .\tests\test_installer.ps1 -ImagePath $image
pwsh.exe -NoProfile -NonInteractive -File .\tests\test_installer.ps1 -ImagePath $image
```

The independent FAT32 test runs in the full Docker SDK image with a read-only checkout, no network and 256 MiB of temporary memory-backed storage. It accepts no input file or device path.

```powershell
$mount = "type=bind,source=$((Get-Location).Path),target=/workspace,readonly"
docker run --rm --pull=never --network none --read-only --mount $mount --tmpfs '/tmp:rw,nosuid,nodev,noexec,size=256m,mode=1777' retron-sq-build python3 -B tests/check_roms.py
```

For a file-backed write test, pass `-ImagePath` and `-OutputFile` to `tests/test_flash.ps1`. Use an unused ordinary filename ending in `.fixture` with 320 MiB of free space. Validate that file with `sgdisk -v`. It is a layout fixture with an empty ROMS reservation.

### Experimental kernel and SDK

Use a clean output directory on a case-sensitive Linux filesystem for [Buildroot](../docker/README.md#optional-buildroot-build). The retained six-core candidate was built in Ubuntu 26.04 WSL with GNU Make 4.4.1, GCC 15.2, Python 3.14 and the SDK's GCC 6.4 ARM toolchain. The ARM checks used QEMU 10.2. Extra WSL build tools were staged temporarily. The Windows wrapper can use the full Docker image for development without installing those tools on the host.

A separate clean SDK build ran as an ordinary user in the Ubuntu 20.04 Docker image, with the project mounted read-only, temporary Linux storage and networking disabled. All sources were available locally for this check, including a separately staged copy of the pinned Snes9x 2005 archive. The build completed in 20 minutes 35 seconds, checked 38 ARM objects and six cores, and passed the image verifier and `sgdisk -v`. That duplicate output was temporary. The SDK cache lock was checked separately with two processes. The default offline packaging build only needs the smaller Docker stage.

For the separate kernel experiment, supply a Linux ARM hard-float compiler prefix to the Windows wrapper. The following examples assume `arm-linux-gnueabihf-gcc` is installed inside Ubuntu WSL. To use a previously built SDK instead, supply its absolute Linux prefix ending in `/host/bin/arm-linux-`. The same commands accept `-Backend Docker` with the full SDK image.

```powershell
.\scripts\build\build_kernel.ps1 -Backend WSL -ConfigOnly
.\scripts\build\build_kernel.ps1 -Backend WSL -OutputDirectory .\release_output\kernel-test
```

This experiment produces **only the boot partition**. Never use it as a whole-disk image. The builder excludes untracked kernel files and local build products. Add new source files to the Git index if they need to participate. Keep experimental output separate from stock inputs. Both WSL with the SDK's GCC 6.4 and Docker with GCC 9.4 produced checked experimental boot images. GCC 9 reported attribute warnings in the legacy module declarations. The kernel remains untested on a console.

### Optional profiles and telemetry

To inspect the profiles on Linux, stage them in a new directory with `sh scripts/device/deploy_audio_fixes.sh ./profiles` and `sh scripts/device/deploy_gpsp_fixes.sh ./profiles`. The release builder already installs the selected profiles. Manual helpers depend on the checked-out overlay.

`perf_telemetry.sh --sample` prints a single reading. With `--once` it appends one line to the device's verified userdata log. Keep it alongside `sys_perf_monitor.sh` for the live display. Copy the text log to the host for analysis. The optional board CSV collector is a separate tool. The simulation creates a labelled fixture. Neither a simulation nor a QEMU run measures console performance.

```sh
python3 -B scripts/device/parse_telemetry.py captured.log
python3 -B scripts/telemetry/simulate_telemetry.py --output simulated.csv
python3 -B scripts/telemetry/plot_telemetry.py --csv simulated.csv --output simulated.png
```

Plotting requires Matplotlib. Use fresh output names.

## First console check

On December 13, 2026, the operator reported flashing the default three-core image from `release_output/` with Etcher and booting the RetroN SQ. The local image still matched the SHA-256 above. A live camera view of the connected display showed the RetroArch 1.7.4 main menu, with Quick Menu highlighted and gpSP v0.91 in the footer. The menu was readable in successive frames. This establishes that the console reached the frontend and produced video. The footer alone cannot establish that a game loaded.

The rear USB-C connection supplied power. The front USB-A port accepts a controller. The stock boot image configures the RK3128 dual-role USB controller for host mode. In the packaged filesystem, `/etc/init.d/S50usbdevice` exits without starting a device service. Windows showed no identifiable console data connection during this check. A passive cable to a PC host port cannot provide gamepad input.

### USB gamepad check

The [test controller](../controller/README.md) uses the original wired SQ pad's captured reports. The PC sent button commands over SSH to a PoE-powered Radxa ZERO 3E. Its USB-C 1 port connected to the SQ's front port through a blocker that the operator confirmed disconnected 5 V both ways. The Radxa reported high-speed USB and the Logitech BRIO showed RetroArch 1.7.4 with **Load Core** highlighted and **No Core** in the footer.

| Controls | Observations on the physical console |
| --- | --- |
| Down and Up | The highlight moved from Load Core to Load Content and back. |
| Right and Left | The highlight jumped to Quit RetroArch and back. Quit was never selected. |
| A and B | Load Core opened and closed. The list showed gpSP, mGBA and VBA-M. No core was loaded. |
| R and L | The highlight moved to Load Content and back. |
| Select | Help for Load Core appeared. B dismissed it. |
| X and Start | X opened Search. Start closed the empty search twice. |
| Y | USB completed the press and release. The main menu and Search showed no visible change. |

Eleven controls produced visible responses. The test ended on Load Core without selecting a game or changing settings. On reconnect, the board sometimes still reported `configured` before the new USB endpoint could transfer data. The bridge now waits for a successful neutral report. Four successive reconnect checks passed, followed by another live menu session. After exit the board had no bound function, test gadget or HID node. No boot settings or services were changed.

The [ARM input test](../controller/README.md#arm-input-test) ran both verified images' RetroArch executables, udev and controller profiles with a generic Linux ARM kernel in QEMU. A small test core saw 13 correct presses and 13 releases in each build, including Y and Up+Right+A. Deliberately assigning Y to an absent button in disposable copies of the profiles failed both tests. This confirms that the check detects a missing Y mapping.

### Makerdiary USB and Bluetooth check

On December 14, 2026 UTC, the [Makerdiary nRF52840 MDK USB Dongle](../controller/README.md#accessories) replaced the Radxa at the console. Before programming, two reads of the original `CURRENT.UF2` and `INFO_UF2.TXT` matched by SHA-256. The private recovery kit includes the original export, board identification, checksums, restoration instructions and the manufacturer's Connectivity 4.1.4 image with S132 5.1.0. All 758 populated export blocks matched the factory image by address. The export covers `0x01000` through `0xE9FFF`. It omits the MBR, bootloader and UICR. Restoring the factory application has not been tested on the dongle.

The first UF2 drive disappeared during the Windows flush. All 654 application blocks matched on readback, but the USB joystick never appeared. Revision 2 checks for USB power already present at startup, increases thread stack space and reports initialization failures with the red LED. Two clean builds matched byte for byte, and each UF2 matched its raw binary. Revision 2 was verified by its USB, Bluetooth and console behavior after programming. The bootloader and SQ card were left alone.

| Check | Observed result |
| --- | --- |
| Windows USB | One joystick at `1209:000C` with the same serial as the Bluetooth endpoint. Down, Y and neutral matched the original controller's eight-byte reports. |
| Console | The paired dongle plugged directly into the front port. The BRIO showed Down, Up, Right, Left, A, B, R, L, Select, X and Start performing the menu actions above. Y had no visible effect. No core loaded or settings changed. |
| Reconnect | Rapid reconnections occasionally timed out or lost the first status read. With fresh service discovery and a single retry limited to connection setup, ten separate status commands succeeded without a retry or another pairing. A separate open session returned 30 consecutive neutral readings over about 66 seconds. |
| Final shell check | Down moved the highlight from Load Core to Load Content. Up returned it to Load Core. The gamepad reported neutral before the PC closed the session. |

The [controller suite](../controller/README.md#accessories) passed 38 tests on Linux. Windows passed 31 and skipped seven native C tests. The suite checks the recorded reports, disconnect handling, prevention of duplicate presses and the application readback boundary. An in-memory comparison using all 654 revision 2 blocks and real export headers also detected a deliberate change to the final application byte.

The operator used Etcher, so this observation does not validate the project's Windows installer, ROMS expansion or FAT32 formatting. No card contents were read back during the observation. The six-core candidate and experimental kernel remain untested on hardware. The build records remain unchanged.

## Remaining hardware checks

Keep the cartridge slot empty until an expendable reader fixture passes the [physical checks](SQ-TEST.md#cartridge-limits). Later, compare ordinary GB, GBC and GBA cartridges, their battery formats and repeated cold starts. The automatic expansion check passed on one 16 GB card. A larger spare would exercise a different FAT allocation size. All six cores completed [ten-minute diagnostics](SQ-HARDWARE.md#sq-12-endurance-runs). The next comparison needs heavier games and longer sessions. A short diagnostic cannot establish full game compatibility. The experimental kernel remains separate.
