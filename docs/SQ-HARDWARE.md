# RetroN SQ bench record

## What to flash and what to collect

Use the [bench procedure](SQ-TEST.md) with a spare card. It covers selecting the image, the offline input and game checks, and collecting kernel and storage evidence. Each observation below identifies the source, since a peripheral described by the SoC may never have been populated on a particular board.

## SQ 12 comparison

**The large drop in available memory seen on SQ 11 did not recur.** The largest drop across nine measured returns to the menu on SQ 12 was 694 KiB. The NES core still showed a smaller, repeated increase in resident memory. This run used an empty cartridge slot.

On December 15 Windows installed the [SQ 12 Universal source build](REMEDIATION.md#sq-12-candidate-checks) on the backed-up 15,634,268,160-byte SQ 11 spare. The installer and a separate readback verified the system and both partition tables. Windows prepared FAT32 with 8,192-byte clusters. The PC verified the six original test files and two public enrollment files, then ejected the card at 22:57 UTC. The working SQ 10 card was kept separate.

The operator saw SQ Unleashed and the menu at about 22:59 UTC. The BRIO recorded 28 matching frames spanning 3.39 seconds, with a maximum sample gap of 0.138 seconds. READY logged a 2.53-second hold. The display used 1280 × 720 at 60 Hz. The startup clock came from the build. The UGREEN CM219 carried the Makerdiary and the StarTech USB31000S (`ax88179_178a`). All 12 controls registered. SQ Check showed ROMS OK, LOG OK, KERNEL OK and CART NONE. The console paired with the bench PC. The restricted SSH status returned all seven additional memory counters. The PC verified START, READY and LATE before RESET.

### SQ 12 menu measurements

For each panel, launch twice, then [measure the idle menu](SQ-ETHERNET.md#compare-returns-to-the-menu) with History selected. Reopen from History three more times and check SAVED on screen and the active core through SSH each time. Close Content and measure the same menu again. All 12 windows covered 10–15 seconds each, with 40 samples in total. The START hash stayed the same. There was no RESET, EXIT, FAULT or recovery flag during the measurements.

| Panel and core | Baseline | Return 1 | Return 2 | Return 3 | Net change in available memory | Change in frontend resident memory |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| GBC, Gambatte | 205,138 | 204,444 | 204,284 | 204,076 | −1,062 | +980 |
| NES, FCEUmm | 203,156 | 202,832 | 202,284 | 201,866 | −1,290 | +1,248 |
| SNES, Snes9x 2005 | 201,452 | 201,384 | 201,292 | 201,300 | −152 | +8 |

All values are in KiB. The four menu readings are medians of available memory. The differences use the first and last median for each counter. The [SQ 11 comparison](#sq-11-timing-and-available-memory) used single samples and a different warmup. It lost 7,764, 7,228 and 8,252 KiB respectively in one return per panel. The two runs support the display cleanup change, but cannot isolate every allocation.

Including the two core switches and their warmups, available memory fell 3,838 KiB. Frontend resident memory rose 3,584 KiB, anonymous memory rose 3,520 KiB and shared memory rose 104 KiB. These counters overlap. Free contiguous memory and free swap ended unchanged. On NES the frontend gained 384, 412 and 452 KiB on successive returns. The [longer series after RESET](#sq-12-reset-and-quit) showed smaller increases interspersed with jumps. One delayed pad acknowledgement left the display on History during SNES navigation. Only the subsequent confirmed launch counted.

### SQ 12 saves and movement

GB, GBC, NES and SNES each showed FIRST and then SAVED. The GBA sequence was mGBA 00 → 02, gpSP 02 → 04, VBA-M 04 → 06, mGBA 06 → 08 and gpSP 08 → 10. Each core restored the preceding score. After 23 sessions including SQ Check, the console was back on History. SSH showed marker 001, score 10 and 200,276 KiB available at 1,140.84 seconds of uptime.

**Idle comparison.** After closing the last game and disconnecting the pad, eight SSH readings on History spanned 1,811.89 seconds. Frontend resident memory stayed at 20,836 KiB and its virtual size at 74,936 KiB. Available memory ranged from 200,248 to 200,460 KiB. The progress and three report hashes stayed unchanged. The idle samples show no continuing resident growth during this interval. They do not establish what happens on another launch.

In [SQ Path](../cfw/hardware/sq_path.c), a 500 ms Right+A press from home moved about 90 game pixels in mGBA and VBA-M (one trial each) and about 60, 63, 63 and 63 in gpSP with the dynamic recompiler off. The BRIO stills were calibrated against home and the diamonds at game x = 66 and 205. The second diamond used for calibration lies four rows below the home line. These are approximate distances. They show slower movement in gpSP for this test. They cannot measure HDMI presentation rate or predict performance in larger games. Keep mGBA as the first choice and preserve the [gpSP workaround](#universal-02-repeat-boots-and-the-internal-reader).

The private record is `archive/sq-reports/sq12-20261215T103122Z`. It includes the install readback, original status samples, `menu-memory.json`, cropped monitor images, `measure-motion.ps1` and the report exports.

### SQ 12 RESET and Quit

With content closed and the pad disconnected, the operator tapped physical RESET. The old frontend exited with code 0 at 3,154.16 seconds of uptime. RESET followed at 3,156.72. The BRIO showed the Main Menu again. The same authenticated SSH connection settings still worked and the boot number stayed at 1. The first new menu sample showed 208,716 KiB available and 12,236 KiB resident, a change of +8,280 and −8,600 KiB since the last History sample. The two screens had different selections.

* History restored 10 in gpSP. SQ Path reached 12. SQ Check restored 001, then 002 after a close and reopen. During the first attempt to navigate to Save States, three short Down commands and A instead closed content. That preserved 002. On the next attempt the operator could see Save States selected after three 145 ms Down presses. The PC verified the highlighted entries before using the slot.
* Slot 0 captured marker 003 with 12/12 inputs. Y advanced the battery marker to 004. A fresh launch showed 004 and 0/12 inputs. Loading the slot restored 003 and 12/12. Two more Y presses reached 005. The network client reported score 12, marker 005 and the presence of a separate state.
* The NES panel then reopened eleven times through History, each time showing SAVED with FCEUmm confirmed over SSH. The first close established a new baseline. Over ten more returns in 205.45 seconds, resident memory after closing grew from 16,964 to 19,372 KiB. Individual increases ranged from 4 to 536 KiB. Available memory fell from 204,384 to 201,448 KiB. The virtual size, free contiguous memory and free swap were unchanged. These were single observations, separate from the earlier timed medians. There is no clear plateau in this sample.
* Across both frontend sessions the PC observed 38 returns from content. Normal Quit returned to SQ Unleashed. The final EXIT at 3,700.87 seconds recorded code 0. SSH confirmed `userdata RELEASED` and 220,140 KiB available a few seconds later. The five final reports matched the RESET export except for EXIT, which was saved separately. Each EXIT log tail included seven display cleanup messages. Neither set contained a FAULT.

**Video.** Before RESET the retained SQ Path counts were 307 of 1,849 video submissions dropped in VBA-M (16.60%), 353 of 1,953 in mGBA (18.07%) and zero of 1,542 in gpSP. The three NES counts retained after RESET ranged from 15.84% to 16.55%. Short tests, a static panel and a slower interpreter limit the comparison. These counts describe the RetroArch video thread. Use [the movement results](#sq-12-saves-and-movement) alongside them.

### SQ 12 first powered-off check

On December 16 UTC the PC checked both GPTs, the original boot chain and system, both FAT32 boot records, 22 folders, six test files and the two public enrollment files. The stock boot copy inside userdata matched the release. Two reads of the 150 MiB userdata partition agreed. Reopening the compressed copy verified its hashes, clean flag and all 19 allocation groups. The five final reports matched the authenticated Ethernet export byte for byte. The earlier EXIT remained separate in the RESET snapshot.

The seven saved files confirmed marker **005**, slot 0 at **003 with 12/12 controls**, SQ Path score **12** and SAVED for each of GB, GBC, NES and SNES. The PC retained this backup before copying the four original [SQ Motion tests](SQ-TEST.md#test-from-the-controller) into a new folder. They added 221,200 bytes. The PC read back all 12 files on ROMS and verified the four programs against their generator before ejecting the card. The firmware remained unchanged.

### SQ 12 second cold boot and movement

The SQ 12 spare booted with four additional tests on ROMS and the same empty cartridge slot. The operator saw SQ Unleashed and the menu. The initial BRIO still was dark, then the Main Menu appeared. READY logged a 2.67-second splash hold request. SQ Check initially showed LOG WAIT and KERNEL WAIT. Both became OK, and the network went from NO LINK at READY to LAN READY at LATE. The boot copy verified. The PC matched the new SSH host code and saved three startup reports.

**Clock and progress.** The kernel started three seconds into 1970 without rtc0. The first backup's ext2 modification time for EXIT was 1,797,335,354, the latest among its five reports. Boot 2 used this value as its recovery source and logged 1,797,335,355 at START. This preserves ordering but omits time spent powered off. SQ Check displayed marker 005. SSH confirmed that the separate state was present. Later, gpSP, mGBA and VBA-M each opened SQ Path through History and displayed SAVED 12. The PC identified the active core each time.

**Motion.** Each program started at FIRST and 0, reached 14 with a one-second Right press and returned to 0 with a one-second Left press. After the input below, each game closed and relaunched from History. The BRIO showed AGAIN and the same position. The pad returned to neutral after each press.

| System | Core | Input from 0 | Before closing | After reopening |
| --- | --- | --- | ---: | ---: |
| SNES | Snes9x 2005 | Right+A twice for 500 ms, pausing at 8 | 14 | 14 |
| GB | Gambatte | Right for 200 ms | 3 | 3 |
| GBC | Gambatte | Right for 400 ms | 6 | 6 |
| NES | FCEUmm | Right for 665 ms | 10 | 10 |

Two quick confirms left the GBC core list open. A separate 150 ms press selected Gambatte. A check of the cropped photos used the two endpoints and center tick to estimate robot position. The target and reload estimates matched within 0.1 tick for all four systems. These stills cannot measure display frame rate. The physical result does not explain the [virtual SNES failure](REMEDIATION.md#sq-12-offline-results).

### SQ 12 repeated NES Motion launches

The second close of SQ Motion NES set the baseline on History. Twenty more reloads and closes spanned 375.53 seconds. The PC confirmed FCEUmm on all 20 launches and no active emulator in the 21 menu samples. Five checks of the report list showed the same three startup hashes. The robot stayed at 10. One still on return 6 was dark. The next launch and menu were visible without intervention. That still cannot distinguish display resynchronization from camera timing.

| Returns after baseline | RetroArch resident KiB | Available KiB |
| ---: | ---: | ---: |
| 0 | 21,560 | 200,500 |
| 4 | 23,244 | 198,768 |
| 10 | 23,252 | 198,836 |
| 20 | 23,264 | 198,220 |

Resident memory grew by 1,692 KiB over the first ten and by 12 KiB over the next ten. The last 16 returns added 20 KiB total. Virtual size held at 77,340 KiB. Available memory fell by 2,280 KiB over all 20. Free contiguous memory and free swap ended unchanged. The resident size nearly leveled off in this series. The [earlier ten returns](#sq-12-reset-and-quit) used SQ Panel NES and a fresh frontend after RESET. Different programs and previous launches limit the comparison.

The private boot 2 evidence includes the startup export, `clock-boot2.json`, `motion-nes.json`, `measure-rail.ps1` and cropped BRIO stills. A PC replay of copies of the four first-boot panel saves in the pinned Windows cores matched every pixel of the expected SAVED frames using palette indices. Each 8 KiB save stayed identical.

### SQ 12 Motion timing

The [BRIO position check](../controller/README.md#measure-movement-on-the-sq-motion-rail) sampled four round trips per system on boot 2. The PC measured the ten interior steps in each direction. It recognized 2,327 of 2,345 samples. The 18 unknown observations were all in the GB trace. Each sweep showed all 14 successive step crossings in separate camera observations. The timing uses the first detected crossing of each half tick and excludes the pauses at the ends.

| System | Recognized samples | Largest gap between recognized positions | Ten steps, median of 8 sweeps | Observed range |
| --- | ---: | ---: | ---: | ---: |
| GB | 548 / 566 | 85 ms | 665 ms | 627–708 ms |
| GBC | 565 / 565 | 68 ms | 686 ms | 611–702 ms |
| NES | 565 / 565 | 68 ms | 641 ms | 621–680 ms |
| SNES | 649 / 649 | 67 ms | 667.5 ms | 615–705 ms |

At four emulated frames per step and an illustrative 60 frames per second, ten steps take about 667 ms. The differences between medians are comparable to one or two camera intervals. Keep the individual traces instead of ranking cores by these numbers. A repeated NES Right press of 665 ms reached 11 instead of the earlier 10. A 65 ms Left press returned to 10. Check the actual position before closing.

The private `rail` directory holds five short numeric traces, the review results and tool hashes. A separate check located the robot in 23 stored screen crops and rejected all 204 comparisons of non-Motion crops with the four profiles. The live negative control on SQ Check also failed to produce a valid trace. These tests do not establish HDMI frame cadence or input latency.

### SQ 12 longer SNES run

On December 16 UTC, three checks of SQ Check over 727.82 seconds showed marker 005, score 12 and unchanged START, READY and LATE hashes. RetroArch stayed at 23,288 KiB resident. This was an idle comparison with the input test open.

The [ten-minute test](SQ-ETHERNET.md#check-movement-during-a-longer-game) used SQ Motion SNES on the same boot. Snes9x 2005 was active at all 21 SSH readings across 600.02 seconds. START matched before and after the run. No RESET, EXIT or FAULT appeared. Resident memory stayed at **32,128 KiB**, virtual memory at 95,812 KiB and available memory ranged from 189,544 to 189,960 KiB. The menu with Load Core selected used 23,272 KiB resident before launch and 23,276 KiB after closing. These two menu readings cannot establish a trend across launches.

Eight short BRIO captures began between 15 and 545 seconds after the first PC sample. Each began at 14, reached 0 on a one-second Left press and returned to 14 on a one-second Right press. All 1,882 samples were recognized. The median time for ten interior steps was **670.5 ms** over 16 sweeps, ranging from 624 to 713 ms. On reopening from History the screen showed AGAIN at 14. The private `snes-endurance` folder holds the numeric traces and timing checks. The [earlier four-system comparison](#sq-12-motion-timing) remains separate.

### SQ 12 without Ethernet

On boot 2 the StarTech stayed on the UGREEN hub. The operator removed only its Ethernet cable while **SQ Motion NES** was running. This differs from unplugging the cable while SQ Check is open. The interrupted measurement retained 11 readings over 300.03 of the requested 600 seconds, all at 24,404 KiB resident. The two camera recordings before disconnection covered eight sweeps with a median of 674 ms over ten interior steps. The private records are `measurements-boot2/motion-nes.json` and `nes-interrupted/summary.json`. Keep them separate from completed runs.

With the cable out, the controller moved the NES robot to 10. SQ Check showed NO LINK, registered five controls and advanced its marker from 005 to 006. Closing and reopening from History restored NES at 10, SNES at 14 and SQ Check at 006. The BRIO estimates for the two robots were 10.04 and 14.02 ticks. The menu remained visible between launches.

The next three History entries ran SQ Path in mGBA, gpSP and VBA-M, in that order. The selected core names were visible on the screen. All three showed **SAVED 12**. One 500 ms Right+A press from home moved about 90, 60 and 87 game pixels respectively, using the [same references as boot 1](#sq-12-saves-and-movement). The [mGBA to gpSP switch](#universal-02-repeat-boots-and-the-internal-reader) returned a playable screen. SQ Check then reopened at 006 with NO LINK. The images and calculation are listed in `offline-path.json` and `measure-offline-path.ps1`. These visual checks alone cannot rule out a background recovery.

During navigation the PC lost its Bluetooth link before A. The client discarded A and prompted again. Subsequent Down presses moved through the main menu instead of History. The BRIO showed Quit highlighted. We returned to History without activating Quit and checked the gpSP label before launching. A neutral message after reconnect only describes the pad's current state. Check for acknowledgement of the specific button and duration before sending the next command.

After Ethernet was reconnected, SQ Check showed LAN READY. The same PC pairing read marker 006 and SQ Path score 12 over the local network. This recovery did not require a controller command or a new pairing.

### SQ 12 endurance runs

Each of the six cores completed a ten-minute session on boot 2 with an empty cartridge slot. The interrupted NES session above is excluded. RetroArch's resident memory stayed constant across 21 readings per session, 126 readings in all.

| Core | Program | Resident memory (KiB) |
| --- | --- | ---: |
| Snes9x 2005 | SQ Motion SNES | 32,128 |
| FCEUmm | SQ Motion NES, repeat | 24,404 |
| Gambatte | SQ Motion GBC | 23,596 |
| mGBA | SQ Path | 24,464 |
| gpSP | SQ Path | 25,540 |
| VBA-M | SQ Path | 24,820 |

The menu measured 23,340 KiB before the NES repeat and after each of the final five sessions. This leaves the [smaller increase across rapid launches](#sq-12-repeated-nes-motion-launches) open. The [movement comparison](../README.md#scoreboard) shows why the video thread's counters alone cannot establish playback speed.

### SQ 12 final backup

RetroArch exited with code 0 and released userdata. After power-off on December 16, two reads of the 150 MiB userdata partition matched. The PC reopened the compressed backup, checked all 19 allocation groups and confirmed the clean flag. Both partition tables, the boot chain, the system and the saved boot copy matched the reference. The PC also verified all 12 files in 23 folders on ROMS.

The five reports from boot 1 and four from boot 2 matched their Ethernet exports byte for byte. All 11 save and state files verified.

| Test | Recovered result |
| --- | --- |
| SQ Check | Marker 006 and a separate slot 0 state at marker 003 with all 12 inputs recorded |
| SQ Path | Score 12 |
| SQ Panel | SAVED for GB, GBC, NES and SNES |
| SQ Motion | GB at 3, GBC at 6, NES at 10 and SNES at 14 |

These results cover the system card. The cartridge slot was empty throughout. The [physical cartridge checks](SQ-TEST.md#cartridge-limits) remain open.

### Recovery from saved userdata

The [offline backup check](SQ-TEST.md#verify-a-saved-userdata-backup) reopened ten existing PC backups. Each compressed and uncompressed SHA-256 matched its manifest. In total 78 reports, 43 library files and ten copies of the stock boot partition matched. The figures count observations across backups, including repeated files. The check did not mount, repair or write any original.

| Earlier exports | Recovery result |
| --- | --- |
| SQ 02 after the third boot, SQ 03 and SQ 04 | The image did not confirm a clean unmount. The 19 per-group bitmap counts agreed with the group descriptors, but their totals differed from the superblock. All three failed the allocation check despite the matching files. |
| Replacement SQ 05, SQ 07, SQ 08, SQ 09, SQ 10 and both SQ 11 backups | All seven reported clean and passed the bitmap and total comparisons. |

The original SQ 05 card that later stopped responding is outside this comparison. The private record is `userdata-recovery-checks.json` in the SQ 12 report directory.

### Offline cartridge archive comparison

The [archive review](SQ-TEST.md#recover-reports-and-backups-on-windows) checked five powered-off exports from SQ 02, SQ 03, SQ 05 on the replacement card, SQ 07 and SQ 08. Each had one 33,554,432-byte copy. The full SHA-256 matched the local manifest, the console's archive message and the known EverDrive Boot1 loader in all five runs. Each contained zero distinct battery snapshots. This establishes repeatable loader copying. The [SQ 08 reader warning](#sq-08-with-the-plugable-at-power-on) still applies. Neither the cartridge microSD library nor the original save contents were verified.

## SQ 11 on a separate 16 GB spare

On December 15 at 02:42 UTC the installer used `-ProvisionOnConsole` on an empty 15,634,268,160-byte spare. SQ 10 remained in the console. Two readbacks matched the 286,720,000-byte Universal image. The compact GPTs matched the release and the last 16,896 physical bytes were zero. Windows showed a 68,599,296-byte unformatted sixth partition at byte 218,103,808 and ejected the card at 02:43 UTC. No games or enrollment files were added on the PC at this point.

### First boot and automatic expansion

**Expansion passed on this card.** The operator saw SQ Unleashed and the menu. The camera timing window ended too early to measure that boot. The BRIO showed RetroArch 1.16.0 browsing `/mnt/sdcard/Roms`, all five system folders and SQ Check. With no cartridge and no enrollment files, SQ Check reported ROMS OK, LOG OK, KERNEL OK, CART NONE and LAN READY. All 12 inputs registered. Slot 0 restored marker 001 from 002. History restored 001 on a fresh launch, then the test advanced the battery marker to 002. SQ Path reached 05 in mGBA and reopened at 05 from History.

Linux saw no `/sys/class/rtc/rtc0` and read Unix time 3 at startup. The build supplied 1797301879. History showed December 15, 2026 at 02:33, and the EXIT sample was 1797302214. This verifies a working estimate. It does not establish the presence or absence of a physical clock chip. The console had no external time source.

| Check | Before power-on | After normal Quit and power-off |
| --- | --- | --- |
| Partition 6 | Offset 218,103,808, length 68,599,296 bytes | Same offset, length 15,416,147,456 bytes, both full-size GPTs matched |
| ROMS | Unformatted | 30,109,663 sectors, 16 sectors per cluster, 15,401,082,880 usable bytes on FAT32 |
| System | System bytes matched the image | Bytes [17,408, 59,768,832) still matched the image. The boot archive also matched. |
| Progress | Empty test saves | Slot 0 held 001 and 12/12 inputs. The battery marker was 002 and the SQ Path score was 05. |

The saved setup result agreed with the GPTs, FAT32 headers, initial allocation entries, both original test files on disk and the three files visible to Windows. The system-card ROMS write counters held at 15 writes covering 152 sectors from READY through LATE and EXIT. The SQ mounted ROMS read-only after preparation. These counters are for partition 6 of the system card. They do not test the internal cartridge reader.

The frontend exited with code 0. The 150 MiB ext2 filesystem was marked clean. The saved copy passed all five read-only e2fsck checks with the same digest before and after. Its compressed backup passed decompression and an independent second read of the card. Four reports were saved. Only after these checks did the PC add and verify the four SQ Panels and both public enrollment files. The original files were unchanged. The private record is `archive/sq-reports/sq11-20261215T024214Z`.

### Second cold boot and clock recovery

The same SQ 11 spare returned to the console on December 15 at about 08:29 UTC with the cartridge slot empty, the UGREEN hub, the Makerdiary and the StarTech USB31000S. The operator saw the logo and menu. The BRIO measured **3.37 seconds** of SQ Unleashed across 28 matching frames with a maximum sample gap of 0.133 seconds. The LATE report identified the previous setup result, skipped setup and verified a read-only FAT mount. History listed both test programs.

Linux again started at Unix time 3 with no registered `rtc0`. The previous EXIT file had a modification time of 1797302215, or 02:36:55 UTC. The new START report identified this exact timestamp in `clock_resumed_from`, then recorded 1797302216. SSH reported `clock report`. This keeps the next session later than the previous one. The console showed about 02:37 when the PC was at 08:29. **Time without power is missing.** The fallback cannot supply wall time for calendar events.

The displayed host code was checked before authenticated access. A clipped camera crop and a misread character caused a pairing rejection. The client withheld its key and a clear view allowed a match. The [BRIO command](../controller/README.md#checking-the-screen-on-windows) now accepts `-WideMenu -LeftMarginPercent 7` for this position. Windows returned 1278 × 892 pixels with this option and the original 1144 × 892 both with zero margin and by default in wide mode. Values outside the 0–8 range were rejected.

SQ Check restored battery marker 002, registered all 12 inputs and advanced to 003. SSH confirmed the new marker after Close Content. SQ Path reopened with 05 in mGBA. The pad collected 11 more diamonds, the saved score read 16 over SSH, and History reopened the game at 16. The paired client also observed `TCP OK` during the subsequent Game Boy check.

### SQ 11 timing and available memory

The [timed client](SQ-ETHERNET.md#measure-a-running-core) recorded 85 authenticated samples over six tests on boot 2. All six stayed on the expected core with no detected session change or supervisor warning. Every sample included the four optional metrics. GPU frequency read 200 MHz throughout. The number of samples varied because the client checks elapsed time on both machines.

| Program | Core | Seconds observed | Samples | Median available KiB | Frontend resident KiB |
| --- | --- | ---: | ---: | ---: | ---: |
| SQ Check | SQ Check | 20.02 | 3 | 204,784 | 13,372 |
| SQ Path | mGBA | 120.00 | 9 | 195,312 | 16,336 |
| GB | Gambatte | 600.02 | 21 | 181,152 | 15,500 |
| GBC | Gambatte | 134.97 | 10 | 166,518 | 15,684 |
| NES | FCEUmm | 600.03 | 21 | 149,332 | 18,248 |
| SNES | Snes9x 2005 | 600.02 | 21 | 125,604 | 27,848 |

Each SQ Panel displayed FIRST on its initial launch and SAVED on its next launch from History. These four programs show static images with no audio. The tests cover startup, display and saves. They do not measure game speed or compatibility across a library.

**Memory dropped between launches.** Resident memory stayed constant within each timed run. To compare like states, the PC recorded the main menu after closing a panel, launched that panel again from History, then closed it to the same menu. Lower available memory in the middle column can include a loaded core. The final column compares only the two menu samples.

| Panel | Menu before (KiB) | Running (KiB) | Menu after (KiB) | Drop between menus (KiB) |
| --- | ---: | ---: | ---: | ---: |
| GBC | 162,020 | 157,900 | 154,256 | 7,764 |
| NES | 146,076 | 141,772 | 138,848 | 7,228 |
| SNES | 130,144 | 117,016 | 121,892 | 8,252 |

The operator tapped RESET and saw the menu return. The previous session recorded exit 0. Available memory rose to 208,844 KiB with the menu running, a gain of 86,952 KiB. SSH still reported boot 2, marker 003, score 16 and the saved state. This points to a problem tied to the frontend session. The [SQ 12 investigation](REMEDIATION.md#sq-12-display-memory-investigation) describes the candidate fix and its limits.

The final Quit returned to SQ Unleashed with exit 0, 220,180 KiB available and userdata RELEASED. The PC retained the five verified reports immediately after RESET and the five after Quit. START, READY, LATE and RESET matched. Each set has its own EXIT.

The [offline report viewer](SQ-TEST.md#recover-reports-and-backups-on-windows) with `--memory` placed the previous EXIT at 2,956.26 seconds of uptime, RESET at 2,958.63 and the final EXIT at 4,810.34. The two EXIT snapshots showed 219,504 and 219,808 KiB available respectively. The game process had already stopped in both. The paired status measurements above capture the drop while the process was still running.

### SQ 11 powered-off verification

Both GPTs, the boot copy, FAT32 geometry, all nine expected files on ROMS and the original setup record matched. The system-card ROMS counters registered no writes during boot 2. All four boot 1 reports were unchanged. Each of the five boot 2 reports matched its final SSH export byte for byte.

The SQ Check battery marker was 003. The separate slot 0 state retained marker 001 and all 12 input flags. SQ Path held 16. The GB, GBC, NES and SNES panel saves each contained the correct system identifier and SAVED marker. No first-boot file was missing from the second userdata snapshot.

The 150 MiB userdata partition had SHA-256 `10bf717e336550b557a097c3b0152c12d7d4889c557920bdea89c5f5b76a1573`. The compressed backup matched a second read, decompressed to the same digest and passed all five checks under `e2fsck -fn` without changing. The private data and comparisons are in `archive/sq-reports/sq11-20261215T024214Z/second-boot` and its parent directory.

## SQ 10 on the replacement card

On December 15 at 00:51 UTC the SQ 09 system, userdata, partition tables and FAT contents matched the recovery set before installation. The installer and a separate readback verified SQ 10 Universal on the same 15,634,268,160-byte card. Both partition tables matched. Bytes [17,408, 218,103,808) had SHA-256 `378b532e8a635c1f7fe1fd4741619649bccbeb815abdba8423a54c2bb984d9a6`. The FAT32 check covered SQ Check, SQ Path, all four SQ Panels and both public enrollment files. Windows ejected the card at 00:54 UTC. The private record is `archive/sq-reports/sq10-20261215T005158Z`.

### SQ 10 cold boot with the StarTech

The operator saw the logo and menu at about 00:57 UTC. On the BRIO, 31 matching frames spanned approximately 3.75 seconds. The first capture helper rounded its gap statistic to whole seconds, so the maximum gap is unknown. READY recorded 2.61 seconds of extra hold. The menu reported 1.16.0. The cartridge slot was empty.

| Check | Physical observation |
| --- | --- |
| Network | The UGREEN CM219 exposed the Makerdiary on port 3 and the StarTech USB31000S on port 4. The driver was `ax88179_178a`. READY showed NO LINK. The PC saw startup by 15 seconds and LATE showed LAN READY. The on-screen host code matched. The controlled link check returned TCP OK. |
| Controller | SQ Check showed 12 of 12 controls. Slot 0 restored marker 001 after it had reached 002. The next menu status and the next launch from History both showed 001. |
| GBA | SQ Path reached 01 in mGBA. gpSP loaded 01, reached 02 and returned the player home with B. VBA-M loaded 02 and reached 04. The monitor showed each score and SSH confirmed each save after closing the game. |
| Other cores | Both GB and GBC displayed FIRST with Gambatte. NES displayed FIRST with FCEUmm and SNES displayed FIRST with Snes9x 2005. SSH identified the active core while each of the four original tests was on the monitor. |
| Menu | The eight Close Content transitions through this point returned to the primary menu. The SSH snapshots contained no recovery flag. START, READY and LATE were exported before disconnecting Ethernet. |

### SQ 10 cable loss and HDMI recovery

With only the StarTech's Ethernet cable removed, SQ Check showed NO LINK and all 12 controls still registered. Y advanced the marker to 002. From History, Close Content worked immediately after Start+Select and two Down presses. The monitor returned to History twice, with marker 002 restored between the two closes. SNES and NES each reopened with SAVED and closed normally. SQ Check reopened with 002 before the cable went back in.

**A physical HDMI retry succeeded.** On the offline NES relaunch, the first camera sample was blank. The next showed SAVED. Between loading FCEUmm and the next video initialization, the pre-RESET EXIT report recorded `SQ HDMI retry: waiting for display modes` followed by `ready after 9 waits`. This used nine of the ten allowed 100 ms waits. Kernel messages recorded an EDID failure at 913.26 seconds and 1280 × 720 at 60 Hz at 913.29 seconds. Another EDID failure occurred at 1,158.31 seconds during RESET. The original SQ 09 crash occurred on a menu return. This run demonstrates recovery during a launch. It does not establish a network cause or cover all possible display delays.

On reconnect, the PC saw LAN READY at 1,069 seconds. The same SSH pairing worked, the controlled link test returned TCP OK and the marker, score and save state were present. No FAULT or recovery flag appeared. One physical RESET produced STOP at 1,157 seconds and STARTED at 1,161 seconds. Both GBC and GB displayed SAVED from History. mGBA loaded 04, reached 05 and passed it to gpSP, which reached 06.

On normal Quit, the logo returned. SAVING at 1,383 seconds became RELEASED at 1,385 seconds. SSH confirmed exit 0, marker 002, score 06 and the SQ Check state. The final five reports included a newer EXIT. The earlier EXIT at 1,158.31 seconds remains in the private `ssh-boot1-reset` snapshot. Its HDMI retry is absent from the final EXIT at 1,382.25 seconds. The other four reports matched byte for byte.

### SQ 10 second cold boot

The SQ was switched off and back on with the same card and peripherals. The operator saw SQ Unleashed and the menu. The BRIO [splash meter](../controller/Get-SQScreen.ps1) measured **3.26 seconds** across 27 matching frames with a maximum sample gap of 0.135 seconds. READY requested 2.40 seconds of extra hold. The PC observed boot 2 at 15 seconds. A new host code was verified against the monitor and the TCP test passed again.

- All eight History entries returned. SQ Check opened with marker 002. SSH also saw score 06 and the state. Loading slot 0 restored marker 001 and the original 12 controls. Undo Load State returned to 002 and the two controls seen on the new session. The counter reached 12 again and the new marker was 003.
- All four panels showed SAVED. Each returned to the menu. VBA-M loaded 06 and reached 07. mGBA loaded 07 and reached 08. gpSP loaded 08 and reached 10. The PC verified each score after Close Content.
- Quit returned to the logo. The PC saw SAVING at 435 seconds and RELEASED at 438 seconds. SSH confirmed exit 0, marker 003, score 10 and the state. The four reports contained no FAULT, EDID error or HDMI retry message. A retry could fall outside the captured portion of the log.

The two boots together included **25 returns to the menu** via Close Content, 17 on boot 1 and eight on boot 2. The six emulator cores and SQ Check appeared in the authenticated status on each boot. None of the 49 stored status samples showed a recovery flag. These short original tests establish launch, display and save behavior on this setup. Longer games, sustained frame rates and a second monitor still need separate testing.

### SQ 10 powered-off readback

On December 15 at 01:46 UTC, the PC opened the 15,634,268,160-byte card read-only. Both GPT copies matched the installed layout. The system region from byte 17,408 up to but excluding 59,768,832 matched the release. Its SHA-256 was `0088c961ab8e9d8bc79318dc96b06f0406a69e1ab4d9f3702a6aac24fc403d4c`. The backup includes all 30 project files and directories on ROMS, including the two public pairing files. It excludes Windows volume metadata and unused space.

The 150 MiB userdata partition compressed to 7,987,965 bytes. Decompressing it reproduced SHA-256 `164a0c5487509a53d823972572e97c2c6c3154ce331a41bda1faa4dd925052d6`. The filesystem was marked clean and passed all five stages of `e2fsck -fn` on the copy. Windows safely ejected the card at 01:47 UTC.

- The [report comparison](SQ-TEST.md) matched all nine final reports byte for byte against the two SSH exports. Both contained START, READY, LATE and EXIT. The first boot also had RESET. Neither boot had a FAULT report or an SD warning. Keep the earlier pre-RESET EXIT separately to preserve the HDMI observation.
- Seven files confirmed the screen results. SQ Check saved marker 003. Slot 0 held marker 001 with 12 of 12 controls. SQ Path saved score 10. The GB, GBC, NES and SNES panels all recorded SAVED.
- History contained all eight entries. **The console clock is unreliable.** All eight `.lrtl` play logs were dated January 1, 1970. The PC reader flags the clock. Use the PC observation times, boot numbers, uptime and save contents to compare runs. The on-device clock remains unchanged.

The private run directory contains `bench-results.html` with 22 monitor photos, `first-backup/manifest.json` for recovery and `first-report/SHA256SUMS.txt` for the exported reports. Keep the backup, enrollment files and observations local.

### SQ 10 longer gameplay check

On December 15, a third cold boot used the existing replacement card, empty cartridge slot, UGREEN hub, StarTech Ethernet, Makerdiary and BRIO. The console ran the original SQ Path demo. The durations below are differences between positive SSH core samples on the same boot. The operator sent movements at intervals, with time between moves. Each game was closed through Quick Menu. The camera showed the score on screen and SSH verified the saved score in the menu.

| Core | Uptime interval in seconds | Elapsed | Score | Travel per 1 s Right press |
| --- | --- | --- | --- | --- |
| gpSP, dynamic recompiler off | 160.84–767.82 | 607 s | 10 → 16 | about 42 pixels |
| mGBA | 801.66–1411.99 | 610 s | 16 → 20 | about 60 pixels |
| VBA-M | 1623.74–2232.86 | 609 s | 20 → 24 | about 60 pixels |

Between mGBA and VBA-M, another gpSP launch restored 20 and returned to the menu. After VBA-M, mGBA restored 24. Twice the PC lost its Bluetooth link before an input. Each time the client discarded the command, reconnected in neutral and accepted the next press. There was no corresponding frontend recovery flag. Normal Quit at about 38 minutes left the logo on screen. SSH reported exit 0, userdata RELEASED, marker 003, score 24 and the SQ Check state present. The four final reports passed export verification. The earlier card backup predates this run.

**How to reproduce the movement comparison.** In [SQ Path](../cfw/hardware/sq_path.c), B puts the player at x=26, y=82. Release B and hold Right alone for 1,000 ms with the Makerdiary. Each update moves one game pixel. The BRIO stills used the same 1144 × 892 crop. A projective fit along y=82 used the left stop (14), home (26) and right stop (225). Four samples per core gave the values above. One extra VBA-M trial had a different camera resolution and was excluded. Press timing, game polling and camera geometry affect the estimate. These are movement comparisons for one small program. They do not measure display frame rate, audio latency or performance on commercial games. Use mGBA first and keep the stable gpSP settings.

Private evidence is in `archive/sq-reports/sq10-endurance-20261215T021100Z`. It includes the cropped stills, measurement script, 25 timestamped snapshots and the final SSH export.

### Video submissions on SQ 10 and SQ 11

The retained EXIT reports include [RetroArch 1.16 threaded video counters](https://raw.githubusercontent.com/libretro/RetroArch/v1.16.0/gfx/video_thread_wrapper.c). When the video thread is still busy with a frame, the next submission can be dropped. The drop percentage is `dropped / (pushed + dropped)`. The counters cover the video driver's lifetime for the test, which can include time in its quick menu. They cannot establish HDMI frame rate, how many distinct pictures appeared or whether a player saw a stutter.

| Retained diagnostic interval | Pushed | Dropped | Dropped share |
| --- | ---: | ---: | ---: |
| SQ 10, SQ Path, mGBA, long run | 30,531 | 7,507 | 19.74% |
| SQ 10, SQ Path, VBA-M, long run | 30,697 | 6,411 | 17.28% |
| SQ 11, NES panel, FCEUmm, long run | 29,964 | 7,468 | 19.95% |
| SQ 11, NES panel, FCEUmm, reload | 681 | 152 | 18.25% |
| SQ 11, SNES panel, Snes9x 2005, long run | 27,415 | 10,712 | 28.10% |
| SQ 11, SNES panel, Snes9x 2005, reload | 889 | 307 | 25.67% |

The SQ 10 log tail includes a short gpSP reload with 4,973 submissions and no drops. Its earlier ten-minute run had already fallen out of the log. The SQ 11 counts are in the interim EXIT saved just after RESET. The final EXIT alone no longer contains them. The static panels can submit identical pictures many times. In the [moving GBA test](#sq-10-longer-gameplay-check), the character still travelled about 60 pixels per second in both mGBA and VBA-M.

The packaged SQ 10, 11 and 12 configurations match for the video and audio settings examined. Global settings use threaded GL, VSync, three swapchain images, audio sync and 64 ms of audio latency. The Gambatte, Snes9x 2005 and gpSP overrides request two images and 80, 96 and 80 ms respectively. These are requested settings. They do not measure the actual queue length or speaker latency.

For SQ 12 use [the same panels and settings](SQ-TEST.md#test-from-the-controller) during the memory check. Save the interim EXIT after RESET before quitting. Compare the same core and duration with `--video`. If drops persist, test smoothness with moving content, the same input timing and synchronized display capture before changing one video setting at a time. Check sound, control response, save reload and the memory trend in each comparison.

### Where the clock check stopped

The recovered Linux 4.4.159 configuration enables `CONFIG_RTC_HCTOSYS`, selects `rtc0` and builds in `CONFIG_RTC_DRV_RK808`. The bundled device tree identifies the Rockchip RK3128 Game Simulator Board. Among its 255 nodes, all four I²C controllers are disabled and have no child devices. No node name or compatible string identifies an RTC or RK808. The nine final reports contain no RTC registration message. The logs have limited coverage and this does not establish what parts are physically fitted.

The ext2 superblock's last mount and write times were 3 and 437 seconds after the Unix epoch. The second Quit occurred at roughly 438 seconds of uptime. These values and the play logs are consistent with the system clock starting from zero. To distinguish a missing clock from a failed read, a future startup report can record the presence of `/sys/class/rtc/rtc0`, its driver name if available, system time and uptime. Collect that evidence before changing the clock or testing games that depend on calendar time.

## SQ 09 on the replacement card

On December 14 at 23:43 UTC, the SQ 08 partition tables, system, userdata and FAT contents matched the recovery set immediately before installation. The installer and an independent readback verified SQ 09 Universal on the same 15,634,268,160-byte card. Both partition tables matched, and bytes [17,408, 218,103,808) had SHA-256 `74d9085493809e83cbb9ec287b19036b95aabe2b66bbe38b0f9ff23559058b68`. The verified FAT32 volume contained the two test files and two public enrollment files. Windows ejected the card at 23:44 UTC. The private record is `archive/sq-reports/sq09-20261214T234319Z`.

The new reader path passed its [simulated USB test](REMEDIATION.md#sq-09-validation). Keep the slot empty for the system test. This run cannot establish the effect of the reader protection on physical cartridge media.

### SQ 09 cold boot with the StarTech

On December 14 at about 23:50 UTC the operator saw the logo and menu with the cartridge out. The BRIO measured **2.87 seconds** over 24 frames with a maximum gap of 0.135 seconds. READY recorded 2.59 seconds of extra hold. Initial HDMI activation now allows 2.5 seconds for the monitor to sync, while the additional hold remains capped at three seconds.

| Test | Physical result |
| --- | --- |
| Network | On the UGREEN CM219 the Makerdiary used port 3 and the StarTech USB31000S used port 4 with `ax88179_178a`. READY saw NO LINK. The PC received LAN READY at 15 seconds. LATE reported LAN READY. The host code on the monitor matched. SSH confirmed the build, the loaded cores and TCP OK. |
| SQ Check | The camera showed ROMS OK, LOG OK, KERNEL OK and CART NONE. The console registered all 12 controls. Slot 0 captured marker 001. Input advanced the marker to 002. Loading slot 0 restored 001. SSH after Close Content and the History relaunch both confirmed 001. |
| Controller | On two occasions Windows canceled a Bluetooth operation. In one case Down had moved the highlight. In the other, it had not. The screen was checked before continuing. The client now distinguishes an interrupted status check from an unconfirmed write and never repeats the command. |
| SQ Path | mGBA reached 01. After closing it, gpSP loaded 01 and reached 05 with directional combinations and A. SSH confirmed 05 after Close Content. The score can be absent from the progress snapshot during play. Check after closing the game. |

### SQ 09 cable loss, video failure and RESET

After midnight UTC on December 15 the operator unplugged only the StarTech's Ethernet cable. SQ Check showed NO LINK. All 12 controls still worked and the marker reached 002. At about 864 seconds Close Content saved SRAM successfully. During the return to the 320 × 240 menu, three consecutive DRM probes each found the single connector disconnected with zero modes. KMS failed, the threaded video driver could not start and RetroArch exited with code 139. The launcher saved FAULT and started a fresh primary menu. History restored marker 002 while the cable was still unplugged.

The outage and the crash occurred on the same run. This does not establish a network cause. In the FAULT snapshot the connector already reported connected but disabled with an empty mode list. RESET and EXIT each included a single EDID error in overlapping kernel history. The PC kept the FAULT record before RESET and compared it with the final export.

Reconnecting just the cable returned LAN READY at about 946 seconds. The same host pairing worked and the controlled check returned TCP OK. SSH confirmed marker 002 and score 05. The advisory sender showed RECOVERY even though the active frontend was RetroArch. One physical RESET produced STOP at 1,269 seconds and STARTED at 1,271 seconds. History restored 05 in gpSP, which advanced to 06. Quit restored the logo. SAVING at 1,572 seconds became RELEASED at 1,574 seconds. SSH confirmed exit 0, the unmounted partition and both saves.

### SQ 09 powered-off readback

At 00:18 UTC both partition tables matched. SHA-256 for bytes [17,408, 59,768,832) was `951e9bdd3451a068adabe33f4be30fe2d340f6114de7dbeae3f78c41054c8ac1`. The 150 MiB userdata filesystem had SHA-256 `c177bf6f0e1d453066fd7f9a2bc3f3f9026aa955aa3e2f3e5bb6b19d1f7e8c74`. Its clean flag was set and all five offline `e2fsck -fn` passes completed without errors. The START, READY, LATE, FAULT, RESET and EXIT reports matched the final SSH export byte for byte. The recovery set includes the matching release reference, both partition tables, compressed userdata and 25 project entries from ROMS. The extracted marker 002, score 06, SQ Check state, History and kernel were checked against the copy. The cartridge slot stayed empty throughout.

## SQ 08 on the replacement card

At 22:42 UTC on December 14, the SQ 07 partitions and FAT files matched the recovery set. The same 15,634,268,160-byte card passed the SQ 08 Universal installer and the independent comparison. Both partition tables matched. Bytes [17,408, 218,103,808) had SHA-256 `e029c4d505da11ed03ae9a10f8496fdb5b8d44133afe9ec83a10caa39774de11`. Both test files and both public enrollment files were verified before Windows ejected the card. The private record is `archive/sq-reports/sq08-20261214T224224Z`.

### SQ 08 with the Plugable at power-on

**Pause cartridge tests on SQ 08 and earlier.** The internal BTE disk and its first partition both counted two writes covering two sectors. They describe the same activity at two levels. The mount was requested and verified read-only, then released. Those counters do not establish which code issued the writes, what the BTE controller did with them, or whether the EverDrive or its microSD changed. They are separate from the system SD card. Keep cartridges out while testing reader isolation.

| Check | Observed on boot 1 |
| --- | --- |
| Startup | The operator saw SQ Unleashed and the menu. A BRIO sample measured 2.13 seconds on screen across 18 frames. The log requested 1.99 seconds of extra hold. The earlier approximately three-second result is monitor and startup dependent. |
| Hub and network | The UGREEN CM219 exposed hub `05e3:0610`, Makerdiary `1209:000c` on port 3 and ASIX `0b95:1780` on port 4. The driver was `asix`. READY showed no link. LATE showed LAN READY. The PC matched the host code on the physical monitor and the controlled link check returned TCP OK. |
| Input and progress | The camera showed 12 of 12 controls. SQ Check restored marker 001 from a state after marker 002, retained 001 through Close Content, then saved 002. mGBA played SQ Path to 01 during the reader test. gpSP loaded 01, reached 05 and restored 05 from History. SSH identified the active cores. |
| Reader | The internal USB device appeared at 152.13 seconds, `sda1` at 153.54 seconds and the read-only FAT mount at 155.22 seconds. At 264.68 seconds CART reported the verified 33,554,432-byte Boot1 loader with the known SHA-256 and a released mount. No `/media/usb0` mount remained. Both stat records already showed the counts above. |
| Shutdown | No RESET was attempted with the cartridge. Quit restored the logo. The PC saw SAVING at 524 seconds and RELEASED at 526 seconds, exit 0. The five SSH reports through EXIT, marker 002, score 05 and state presence were verified before power-off. The reader counts stayed unchanged. |

The second cold boot used the same system card with the cartridge slot empty. USB still reported `0b95:1780` and `asix`. The camera showed marker 002 before input, then 12 of 12 and marker 003. A new SSH host code was matched and the link check passed. SSH confirmed marker 003, score 05 and the state after Close Content.

The operator confirmed the Plugable label. One initial RESET tap produced no observed restart. After the next tap the PC saw STOP at 393 seconds and STARTED at 395 seconds. The menu returned to Load Core. History restored score 05 and the link check passed. Normal Quit produced SAVING at 455 seconds and RELEASED at 457 seconds, with exit 0.

### SQ 08 with the StarTech at power-on

On boot 3 the slot stayed empty. With the same UGREEN CM219 and Makerdiary on port 3, the StarTech USB31000S appeared as `0b95:1790` on port 4 and bound to `ax88179_178a`. The BRIO measured 2.77 seconds of logo over 23 frames. READY showed no link, then LATE showed LAN READY. The PC saw the startup announcement by 15 seconds, matched the new host code on screen and confirmed TCP OK.

The console restored marker 003, registered 12 of 12 controls and saved 004. mGBA loaded 05 and reached 06. gpSP loaded 06 and reached 07. The Bluetooth connection to the controller occasionally needed reconnection while SSH stayed up. Quit restored the logo. SAVING at 306 seconds changed to RELEASED at 308 seconds, exit 0. No RESET was used on this boot.

### SQ 08 powered-off readback

At 23:17 UTC on December 14, both partition tables matched. The SHA-256 of bytes [17,408, 59,768,832) was `edda8d35b849f296879ca0590eca4720b19aacd15812a305f0d7e75ca3fa6de0`. The 150 MiB userdata partition had SHA-256 `4134395a68b4f7cb1b942076a907e4be4474970330efc12db1ef56125970bf96`, a clean ext2 flag and a clean five-pass offline `e2fsck -fn` result. All 14 card reports matched the final SSH exports from the three boots byte for byte (5, 5 and 4). The recovery set includes both partition tables, compressed userdata, 25 ROMS entries and the matching release reference. Marker 004, score 07, the state, History, kernel and known Boot1 loader were verified. The EverDrive update was deferred.

## SQ 07 on the replacement card

On December 14 Windows confirmed both USB Ethernet adapters on the UGREEN CM219 (hubs `05e3:0610` and `05e3:0626`). The Plugable USB2-E1000 identified as `0b95:1780` and the StarTech USB31000S as `0b95:1790`. These select different drivers. See the [Ethernet bench guide](SQ-ETHERNET.md).

At 21:50 UTC the same 15,634,268,160-byte replacement card passed the SQ 07 install and independent comparison. The SHA-256 for bytes 17,408, 218,103,808) was `885aedf313356aab1fbd685a304693a5a099a0125eaef0ab3c114a60031e2f39`. Both GPTs matched the card-sized layout, both test programs and the public enrollment files matched the PC, and Windows ejected the card. The private install record is in `archive/sq-reports/sq07-20261214T215001Z`.

### SQ 07 offline run

The first boot on December 14 started with the Makerdiary directly in the front port. Both network dongles and the UGREEN were still on the PC. The operator saw the logo and menu. The BRIO showed the physical menu at 21:55 UTC, then SQ Check with `ROMS OK`, `LOG OK`, `KERNEL OK`, `CART NONE` and `NO ADAPTER`. RetroArch's Network Information listed loopback alone.

| Check | Physical result |
| --- | --- |
| Controls and test state | All 12 inputs registered separately. Slot 0 restored 001 after Y changed the counter to 002. A fresh launch showed 001. The audio channels were last confirmed by ear on SQ 03. |
| History | SQ Check and gpSP both moved from Resume to Close Content with two Down presses immediately after reopening from History. No intermediate A press. The same two directions also worked on mGBA. |
| SQ Path battery save | mGBA 00 → 01, gpSP 01 → 02, gpSP via History 02, VBA-M 02 → 03, mGBA via History 03 → 04, gpSP via History 04 → 05. Both mGBA to gpSP transitions displayed the game. A accelerated movement and B returned the player home. |
| Local databases | Database Manager opened lists of titles for GBA, GBC and GB with no network. |
| System Information | RetroArch 1.16.0, build date December 14, GCC 6.4.0 32-bit, ARMv7 revision 5, NEON and VFPv3/4, four cores, KMS, memory display 99/243 MB and `Hyperkin_SQ.cfg` on port 1 (4617/12, `1209:000c`). |
| Late reader | By 22:07 UTC the diagnostic showed `CART LOADER`, marker 001 and `NO ADAPTER`. The game had closed before any hub change. The known loader does not expose the EverDrive microSD library. |

The four `offline-*` directories under the private installation record contain 28 checked BRIO stills. The Ethernet and card readbacks below confirmed the saved progress.

### SQ 07 with the Plugable adapter

The UGREEN hub, Makerdiary and Plugable USB2-E1000 were connected after the offline tests. The adapter used `asix`. DHCP, the optional DNS and TCP check, opt-in live status, display-code pairing, key-only SSH and checked report export worked. The PC used Bluetooth for game input and the BRIO for video. The SSH account could report the active core, pad, progress and exit state. It did not provide a remote shell or export the library.

| Time since boot | Observed on the SQ |
| --- | --- |
| 152–264 s | The internal reader appeared on `3-1`. Its first FAT partition was `sda1`. The CART report at 263.92 s verified the known loader and showed the read-only mount still present. |
| 1,021–1,035 s | The front pad disconnected, then the internal reader disconnected at 1,032.62 s. The hub appeared at 1,033.70 s and the adapter followed. The sequence does not establish why the internal reader disconnected. |
| 1,156–1,190 s | SSH reported `TCP OK`, marker 001 and score 05. Marker 002 persisted after Close Content. The internal reader returned as `sdb1` with the same 161,792 sectors. |
| 1,302–1,306 s | Physical RESET produced an EXIT report followed by RESET. The kernel reported two buffer I/O errors on the old `sda1`. The old read-only mount still occupied `/media/usb0`. The new probe correctly refused this mismatch and SQ Check showed `CART CHECK`. These messages do not prove that data reached the cartridge. |
| 1,391–1,473 s | Ethernet remained up. With a fresh neutral controller report, SQ Check started at 0/12 and then registered all 12 deliberate inputs. gpSP displayed score 05. After Quit the PC saw exit 0, userdata released, marker 003, score 05 and the SQ Check state. |

At 22:25 UTC the replacement card matched both GPTs and the SQ 07 system area. The ext2 clean flag was set and `e2fsck -fn` passed all five stages. The six final reports retrieved over SSH matched the card byte for byte. The 32 MiB loader matched the previous SHA-256, and both saves and the state were present. The private record holds 11 additional BRIO stills, the on-card boot partition copy, verified library and reports, and the recovery archive. Its `first-backup/manifest.json` digest is `a79fec144b59b982d0337b46fb93d4edcd0a5e194816f80b4148c25979ffb60d`. The recovery set includes the public enrollment files only. Keep it private.

## Physical observations

The local `screenshots/` folder contains nine photographs of the monitor taken on June 25, 2026. They document software and what the console reported. No picture in this set shows the circuit board. The photos stay in the private checkout. All times below are from filenames, without a timezone assumption.

| Source | Observation |
| --- | --- |
| `photo_2026-06-25_13-22-00.jpg` | RetroArch 1.16.0, built June 25, GCC 6.4.0 32-bit, ARMv7 processor rev 5, four cores, NEON and VFPv3/VFPv4. Linux 4.4, KMS video context, 44/242 MB. Port 1 reports `Hyperkin_SQ.cfg` and 11812/18538 (USB `2e24:486a`). |
| `13-21-57` and `13-21-54` | The frontend lists KMS/EGL, udev, EGL, OpenGL ES, ALSA and LibretroDB support. X11, Wayland and Vulkan are marked unavailable in that build. |
| `13-21-48` and `13-21-51` | Compressed file support, dynamic libraries, GLSL, FFmpeg and FreeType support. The network photo with `(2)` shows only the loopback interface. |
| `13-21-49` | Database Manager reports “Directory Not Found”. Compiling database support alone does not populate the databases. |
| `13-22-03` and `13-22-06` | Load Content offers `/media`, `/mnt` and `/`. Main Menu shows RetroArch 1.16.0 with no core. |
| [Earlier boot log (private) | Linux BRK01 4.4.159 armv7l, six partitions on `mmcblk0`. The early snapshot precedes USB disk appearance. |
| Post-boot log (private) | Mali Utgard at `10091000.gpu` and HDMI at `20034000.hdmi`. Some earlier boots reported EDID failures. |

### Earlier project sessions

I checked the prior RetroN SQ sessions in the local Orca index. The original firmware investigation (session `17fa1cbe`, user entry 336 and `cfw_goals_and_next_steps.md`) requested a kernel or onboard-storage capture. The June 25–26 conversation (`7ccd7321`, user entries 2100 and 2269) includes two full boot logs. The two image attachments in that session show a zswap chart and a missing-partition-table warning. The chart is not evidence of memory pressure on this unit. The screenshots listed above are the most useful photographic evidence I could locate.

- Both boot logs identify the Rockchip RK3128 Game Simulator Board, four ARMv7 processors, Linux 4.4.159 and a 53.7 GiB SD card at `mmcblk0`. The kernel reported 231244 KiB available out of 260096 KiB, 16 MiB of CMA and a 50 MiB zram device. These are readings from those boots. zram uses existing RAM.
- The controller enumerated as `2e24:486a` on `usb 1-1`. The internal OHCI path is bus 3. The kernel reported ALSA card 0 as `rockchip,rk312x-codec`. Identify the active HDMI path in each new report before changing audio routing.
- Both logs show failures initializing `rkflash[1]` and `rkflash[2]` and a failed probe at `1020c000.sfc`. The local boot log (private) contains the same evidence. There is no confirmed second storage chip available for imaging. Do not assume that `mmcblk0` is an eMMC or that the internal cartridge reader is an onboard flash disk.

### Stock boot partition inspection

The 8 MiB `firmware/boot-stock.img` uses the legacy Android header and a Rockchip RSCE directory. [The extraction tool](../scripts/device/sq_boot.py) checks SHA-256 of the entire input and each output before publishing a new folder. The private reference is in `archive/sq-hardware/stock-4.4.159/`. These files came from preserved stock bytes. New boot captures go under `archive/sq-reports/`.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `boot-stock.img` | 8,388,608 | `f911da5413e67f5bf23b0c796ccb97bdf4a09d4c7a040bb246ab4ad18ba9d469` |
| `zImage` | 3,890,600 | `ef7a4ce8608b6b355207c7ce2c7195581a63cdf4f4381d9437b445ddb8998b90` |
| `Image` | 9,666,560 | `17a6fceba05bb3faa9e260150d338dcad386e017a4de591c430ec7a1db4ea9f9` |
| `kernel.config` | 90,561 | `920c3f787e57bf1449b59d7f595973e1ba1d15088aa9855d61f5a2f4cb654bd3` |
| `rk-kernel.dtb` | 44,911 | `bd2622d5cc70cc13c622654bc83a77f6573f15a7000507155eb7b70ebccb6c32` |

The DTB specifies four Cortex-A7 CPUs and a Mali-400 GPU. The 4-bit SD host at `10214000` is enabled. The auxiliary 4-bit host, 8-bit eMMC host, parallel NAND, generic SPI controller and three UART nodes are disabled. The serial flash controller at `1020c000` is enabled. The kernel includes Rockchip SFC NOR/NAND support with generic MTD disabled. A failed probe cannot distinguish an unpopulated chip from a hardware or driver issue. No active bus probing is required to collect this evidence.

The stock device tree and `kernel/arch/arm/boot/dts/rk3128-brk01.dtb` differ. The checkout adds forced HDMI output and timing parameters and uses HPOUTL/HPOUTR in place of HPOL/HPOR in the audio routes. The release keeps the stock boot partition. `rk-kernel.dts` in the reference folder is a readable decompilation. Recompilation preserved the property listing but changed binary metadata, so retain the original DTB as the reference.

To reproduce the local extraction in a new directory, run the first command with Python. The second is optional on Linux with device-tree-compiler.

```sh
python -IB scripts/device/sq_boot.py firmware/boot-stock.img --output archive/sq-hardware/stock-check
dtc -I dtb -O dts -o archive/sq-hardware/stock-check/rk-kernel.dts archive/sq-hardware/stock-check/rk-kernel.dtb
```

## December 14, 2026 UTC

The current three-core image came from `release_output/` via Etcher. The Logitech BRIO showed RetroArch 1.7.4 built May 4, 2021 (`b140e78`), GCC 6.4.0 32-bit, Linux 4.4, four ARMv7 cores, NEON and VFPv3/VFPv4. The screen reported 21/243 MB at that instant. USB 4617/12 (`1209:000c`) is the Makerdiary test pad. The original pad uses the other identifier above. The differences in available memory between kernels and sessions do not establish a change in physical RAM.

The operator identified the inserted cartridge as an EverDrive GBA Pro. I used RetroArch's directory browser to inspect names only.

- `/sys/block` listed `mmcblk0`, `sda` and `zram0`. The SCSI disk had `sda1`.
- `/sys/bus/usb/devices/3-1:1.1/host0/target0:0:0/0:0:0:0/block` contained `sda`. The front USB controller is separate from this storage interface.
- `/media/usb0`, `/mnt/sdcard` and the starting directory `/userdata/rom` had no visible entries. A filtered file browser cannot establish the filesystem type, mount state or whether the reader exposes a complete ROM. A device node is insufficient evidence to write to a cartridge.
- Database Manager showed “No items”. The stock-derived candidate created a database directory but supplied no RDB files. The archived v3.8.47 image has three Game Boy databases and RGUI assets.

[Hyperkin's FAQ](https://wholesale.hyperkin.com/pages/faq) describes why this family of consoles cannot normally run an EverDrive. The SQ's emulator needs a readable game image. Access to the flashcart's own menu, mapper hardware and microSD card cannot be assumed. Test ordinary GB, GBC and GBA cartridges separately. Keep irreplaceable saves backed up.

### Universal 01 on the console, December 14 UTC

The operator saw a blinking SQ light and a blank monitor with an input signal. The BRIO showed no menu. The front Makerdiary returned neutral on two separate status checks, then accepted and released Start+Select without any visible change. The reports explain the blank screen. Do not use the light alone to infer a boot stage.

The private read-only capture is under `archive/sq-reports/sq01-20261214T054520Z/`. It includes the two partition tables, the compact backup, compressed ext2 userdata, checksums and a verified export. The card held two boots of `SQ universal 01 RetroArch 1.16.0`. The eight text records, first kernel copy and second verification all survived. There were no archived games or saved games. The bytes of the loader region, U-Boot, trust, boot and rootfs matched the SQ 01 build.

To check the eight original records again without attaching a reader, run this on the bench PC.

```powershell
python -IB scripts/device/review_sq_reports.py archive/sq-reports/sq01-20261214T054520Z/export
```

| Physical observation | Implication |
| --- | --- |
| Linux reported 231244 KiB available out of 260096 KiB and a 52428800-byte zram device. The boot copy matched the stock 8 MiB partition above. | The bootloader, kernel and writable SD userdata were working. |
| Both late reports showed the interactive CPU governor, a 1,296 MHz limit, the GPU at 200 MHz and the memory controller at 456 MHz. The CPU snapshots were 696 MHz and 1,008 MHz. zswap was disabled and 51,196 KiB of swap was free. | These are readings after the frontend exited. They cannot establish in-game speed or memory pressure. |
| Both probes returned `0 0 0` for serial NOR and NAND. The driver failed at `1020c000.sfc`. The only MMC storage identified was an SDHC card. | The kernel exposed no additional onboard storage to back up. The kernel copy was read from SD partition 3. |
| ALSA listed two playback devices on card 0. The routing file contained `hdmi`. | The configured output still requires a listening test. |
| HDMI-A-1 was connected and enabled with 1280×720 at 60 or 50 Hz and 720×576 at 50 Hz. The framebuffer was 1280×720 at 32 bpp. There were six EDID errors per boot. | The kernel could see a display. The reports do not establish whether the EDID errors caused the missing active encoder. |
| RetroArch found the connected output and three modes but could not match a DRM encoder. KMS device selection failed. The video thread pushed zero frames. Both runs exited with code 1. The EXIT reports were sampled at uptime 10.24 and 9.67 seconds. | The blank display occurred in frontend video startup. The menu was launching without cartridge content. |
| USB controller `1209:000c` appeared on bus 1, with `js0` and `event2`. The internal OHCI controller existed but no cartridge disk was reported on either run. | Controller enumeration and the internal reader are independent. This observation differs from the earlier three-core session. |
| The card had 30,535,680 sectors. The headers described its full size. The protective MBR, six partition entries and old backup at sector 559967 matched the compact image. ROMS remained 133,983 sectors. | SQ 01 declined expansion and selected local storage. The second boot skipped the attempt. The capture cannot tell which component moved the GPT headers. |

The [display regression](../tests/test_sq_display.py) checks the original refusal and the patched route against the same fixture. The [partition tests](../tests/test_universal.py) check both captured table hashes, successful setup and refusal when metadata differs. The [reader](../scripts/device/read_sq_reports.py) recognizes the intermediate layout only when all three table copies match.

### Universal 02 installation, December 14 UTC

The SQ 01 capture was verified before reusing the authorized 15,634,268,160-byte test card. The first installer run stopped when Windows returned an empty GPT after clearing the disk. After verifying the same reader, empty GPT, zero partitions and saved evidence, the corrected installer completed at 06:13:53 UTC. An independent check at 06:13:56 compared both GPTs with the full-size plan and the entire region from byte 17,408 up to partition 6 with the SQ 02 image. The SHA-256 of that region was `9679770db03558f3144b38972d55966677dc619b771366530ca249cf76687b2b`.

Windows reported six partitions and a healthy FAT32 ROMS volume with 15,399,362,560 bytes. SQ Hardware Check and SQ Path were copied to it and read back with the expected hashes. The reader was ejected. The private receipts are `install.log` and `install.json` under `archive/sq-reports/sq02-20261214T061326Z/`. This installation bypasses first-boot expansion.

### Universal 02 on the console, first boot

The operator powered on with the Makerdiary in the controller port. The BRIO showed **RetroArch 1.16.0, December 14 2026, GCC 6.4.0, 32-bit, KMS** in System Information. The exit report confirms HDMI connector 62, encoder 61 and CRTC 59. GL used 1280×720. Two EDID errors were still recorded. The 1.7.4 recovery menu was unnecessary.

| Test | Result |
| --- | --- |
| Menus and database | Load Core listed Gambatte, mGBA, VBA-M, gpSP, FCEUmm, Snes9x 2005 and SQ Hardware Check. Database Manager opened title lists for GB, GBC and GBA. Listing a core does not establish that it runs. |
| Storage and reporting | Start Directory opened `/mnt/sdcard/Roms`. The reports confirmed a read-only FAT mount and a saved stock boot image. No `.sq-attempt` directory was created. SQ Check showed `ROMS OK  LOG OK  KERNEL OK  CART NONE`. The reader probe reported no disk at the internal path. |
| Input | The Makerdiary selected `Hyperkin_SQ.cfg` on port 1. SQ Check progressed from 0 to 10 to 12/12 separate controls. The log reached input mask `fff`. Start+Select opened Quick Menu. |
| State and battery | Y changed the marker to 001. After saving state slot 0, Y changed it to 002. Loading that slot restored 001. Close Content returned to the main menu. The extracted 32-byte battery file contains marker 1. The state file is 69 bytes. |
| GBA | SQ Path ran in mGBA. Right, Up+Right and accelerated movement raised the score from 00 to 03. B moved the player home and preserved the score. Start+Select and Close Content returned to the menu. The exported 32,768-byte save begins `53 51 50 01 03 fc`. |
| Audio | ALSA initialized playback device `hdmi` with a 3,072-frame buffer. L and R registered. The operator could not confirm the sound, so audibility and stereo separation remain open. |
| gpSP | Selecting SQ Path again with gpSP left a blank gray screen with HDMI signal. Start+Select did not restore the menu. History lists gpSP most recently, then mGBA, then the diagnostic. RetroArch exited with status 139 at about 505 seconds of uptime. The captured verbose frontend messages ended during SQ Check. The exact failing instruction and component are unknown. |

The PC read the card without writing to it at 07:33 UTC. Both GPTs, the system through rootfs and both FAT test files were unchanged. The private `first-boot/` folder holds selected cropped screen captures. The `first-report/` folder contains four verified reports, a boot image and its verified components, the diagnostic load history and three progress files. Read-only `e2fsck -fn` on the offline userdata copy found mismatched free block and inode counters after power-off. It reported no other errors. No repair was made to the card.

```powershell
python -IB scripts/device/review_sq_reports.py archive/sq-reports/sq02-20261214T061326Z/first-report
```

### Universal 02, repeat boots and the internal reader

On the second cold boot gpSP worked first from History and loaded score 03. It reached 04, then mGBA reached 05. Selecting gpSP again left HDMI active with a gray screen. The second exit code was 139 at about 895 seconds. The operator heard the repeated SQ Check tones on this run. A second read-only recovery verified the score and the saved state.

On the third boot the only core option deliberately changed was **gpSP → Dynamic Recompiler → Off**. The same program went from 05 to 06 in mGBA, 07 in gpSP, 08 in VBA-M, 09 in mGBA and 10 in gpSP. The two mGBA → gpSP transitions now worked. gpSP ran more slowly. This identifies a useful mitigation. It does not locate the original fault.

The startup probe's missing disk was temporary. The BTE GB Dumper appeared at USB `3-1` around 152 seconds after power-on, followed by `sda1` around 153.5 seconds. With the EverDrive GBA Pro still inserted, physical RESET from History triggered a read-only FAT mount and a long check. The probe found two nonempty files, one supported GBA file and no matching battery data. The verified 33,554,432-byte copy was `Boot1 [9b04f600f633].gba` with SHA-256 `9b04f600f6336c0f35f07757c2da45f32016d3bb8c64f83d284a5c6862afa435`. Both gpSP and mGBA displayed solid blue with this loader. Neither exposed the EverDrive menu or microSD library. A local emulator save beside the other saves is not evidence of a cartridge save.

Normal Quit returned code 0. The third recovery contained 12 reports, marker 001 and score 10. In the private `archive/sq-reports/sq02-20261214T061326Z/` record, `first-report`, `second-report` and `third-report` preserve the sequence. The `pre-sq03-backup` recovery manifest has SHA-256 `cc5b88dd9d4b5b7afa207ec58bea6fed0a79a9fc30de109932e817ebdcc3048f`.

### Universal 03, December 14 UTC

The Windows installer and independent readback ran from 08:53:27 to 08:54:02 on the same spare card. The system region from byte 17,408 up to 218,103,808, exclusive, had SHA-256 `45b17128012dbbf6f2ec9675f113bc2346f8685824900ae6ab3452b537096482`. The operator left the EverDrive in place.

| Check | Physical result |
| --- | --- |
| Delayed reader | USB appeared at 152.38 s and partition 1 at 153.51 s. The background check mounted FAT read-only around 157 s. At 264.98 s the report confirmed the same Boot1 digest. SQ Check changed from `CART NONE` to `CART LOADER` without a RESET or interruption. |
| Controller and sound | 12/12 controls. The operator confirmed the lower tone on the left and higher tone on the right. |
| State | Marker 001, slot 0 saved, marker 002, slot 0 restored to 001. |
| SQ Path | Score 00 → 01 mGBA → 02 gpSP → 03 VBA-M → 04 mGBA → 05 gpSP. A accelerated, B returned home and gpSP showed Dynamic Recompiler off. |
| Physical RESET | The menu returned without starting the blue loader. Both the marker and score survived. SQ Check showed a stale `CART CHECK`. The exit report verified the existing loader backup. |
| Normal Quit | Exit 0. The read-only check at 09:20 found five reports, two battery files, one state and the 32 MiB loader. The offline filesystem check found stale free block and inode counts. |

Private record `archive/sq-reports/sq03-20261214T085327Z/`. The `first-backup/manifest.json` SHA-256 is `7e70730ca804b987443749103bbadbea9b8c66381374e95ac227758f92b90723`.

### Universal 04, December 14 UTC

The installer and independent check ran from 09:35:10 to 09:35:45. The same system region had SHA-256 `9ba8f2f1cc124e9bb83cdc644d3b1c9c422f3a62e944f5ba70bd5384445d9968`. The operator saw **SQ Unleashed** briefly before the menu. The START report at 4.01 s showed a successful draw and enabled HDMI. READY was at 6.35 s. The BRIO also showed the artwork when RetroArch released the screen after Quit.

SQ Check registered 12/12, marker 001. SQ Path reached 01 in mGBA and 02 in gpSP. The dumper appeared at 152.37 s and its partition at 153.50 s. Both the background scan at 157.37 s and the new RESET report at 585.12 s recorded a verified read-only mount with zero nonempty files visible to the scanner. SQ Check reported `CART EMPTY` each time. The BRIO then showed a file named exactly `.gba` in RetroArch at `/media/usb0`. It was left unopened. The shell glob omitted dotfiles, so these reports cannot establish its size, contents or identity.

The first EXIT was 0 at 912.81 s. A separate short boot recorded START and READY before the card was removed. Its cause is unknown. The 09:57 readback verified all eight reports, kernel, marker 001, score 02 and history. The offline ext2 copy was marked unclean with a discrepancy of 53 free blocks and two inodes. This final snapshot cannot establish the first boot's unmount result. No repair was attempted.

Private record `archive/sq-reports/sq04-20261214T093510Z/`. The selected filename and post-Quit logo are in `reset/04mediaGbaHD.jpg` and `quit/04afterquit.jpg`. The `first-backup/manifest.json` SHA-256 is `2815d7e792d610772cc3c2e04a8e34458f64f590aa812014dda4fa0b0f980355`.

The recovery sets above retain checksummed logical userdata, both partition tables, the original release reference and the project FAT tree. They exclude unallocated space and Windows volume metadata. Keep all console reports, game images and progress private.

### Universal 05, December 14 UTC

The installer and independent checks ran from 10:03:08 to 10:03:44 on the same authorized 15,634,268,160-byte card after comparing its contents with the SQ 04 backup. Both GPTs matched. The region from 17,408 up to 218,103,808, exclusive, had SHA-256 `e9687041d4abafc1f742a5e8ba6a9894e5c940306426c9ed198b2f88d36a8247`. Both diagnostic files passed FAT32 readback before ejection.

At cold boot with HDMI selected, the BRIO detected the two logo colors in 26 frames spanning 3.136 s. The saved peak frame shows SQ Unleashed. Sampling was about every 0.13 s, so report this as **about 3.1 seconds visible**. The operator confirmed the timing looked right. The main menu followed. Private record `archive/sq-reports/sq05-20261214T100308Z/first-boot/` includes `05logo.jpg` and `timing.json`.

The paired Makerdiary controlled the menu. SQ Check opened from the FAT32 Start Directory with `ROMS OK  LOG OK  KERNEL OK  CART NONE`. All 12 inputs registered. Slot 0 saved marker 001, Y incremented it to 002, and Load State restored 001.

SQ Path scored 01 in mGBA. After Close Content, gpSP opened with that score and reached 02. Reopening SQ Check restored 001 and showed `CART LOADER`. The reader directory displayed `Boot1.gba` this time. It was left unopened. SQ 05 therefore exercises the filename-only case in synthetic tests, with physical confirmation of that branch still pending.

After the operator tapped physical RESET, History gave way to the main menu. Reopening SQ Check showed `CART LOADER` and 001, and gpSP restored score 02. The incorrect `CART CHECK` from SQ 03 did not recur. For both History launches, the first Quick Menu showed Resume and ignored Down twice. Pressing A once with Resume highlighted allowed Down twice to select Close Content. This was also reproducible in the ARM guest. Load Content accepted Down directly. After normal Quit the monitor again showed the earlier artwork.

**The first test card stopped responding.** After Quit, the original reader did not present a removable disk. A second reader registered as D: but reported `No Media`, zero capacity and no partitions. The operator tried the same card in the SQ again. It did not boot and the BRIO showed a dark screen. The original reader subsequently reported the full 15,634,268,160 bytes of a different card with a single FAT32 partition. Both cards have the same nominal capacity.

No post-run read, repair or reflash of the first card was possible. The 34 camera frames, timed logo observation, installer log and initial write verification survive. There is no export of the final SQ 05 reports or saves from this card. The earlier SQ 04 recovery set passed another checksum verification. A review of the 45 exported reports from SQ 01 through SQ 04 found no recorded SD I/O error. Those reports cannot establish the cause of the failure or the state of the filesystem after the SQ 05 Quit.

## SQ 05 replacement card

On December 14, 2026 UTC the replacement card passed installation and independent readback. Both GPTs and the bytes from 17,408 to immediately before ROMS matched the first SQ 05 installation. The operator saw the logo and menu. The BRIO counted 17 frames over about 2.0 seconds with the stricter calibrated threshold. The on-card report recorded 2.31 seconds of additional logo hold. The earlier 3.1-second reading and this camera sample used different detection thresholds.

All 12 controls registered. SQ Check restored marker 001 after changing it to 002. SQ Path reached 01 with mGBA and 02 with gpSP. This run ended with Close Content and Quit without physical RESET. The system card went directly to the PC after power-off.

The replacement was readable at 21:21 UTC. Both GPTs and the boot chain through rootfs still matched. The on-card START, READY, LATE, CART and EXIT records were verified. The internal GB Dumper appeared at 152.43 seconds. CART at 264.66 seconds confirmed the 33,554,432-byte Boot1 loader with the same known hash. EXIT at 372.03 seconds recorded code 0. The ext2 copy was marked clean and passed all five e2fsck read-only phases. The marker, score, state and History entries were present on the card. The 23 project FAT entries matched, including both original tests.

The verified 157,286,400-byte userdata SHA-256 was `a1c31963a0ff119780de1d7cb1fa31bd0ba1a591da65007668c4c29db38927cd`. Private evidence and the verified logical backup are under `archive/sq-reports/sq05-spare-20261214T105636Z`. This result confirms a normal shutdown on the replacement. The original failure remains unexplained.

## Adapter inventory

The owner supplied ten equipment photos on December 14. Windows confirmed the UGREEN CM219 (25851) hub's two interfaces as `05e3:0610` and `05e3:0626`. The USB2-E1000 enumerated as ASIX AX88178 `0b95:1780` revision 0001. The StarTech USB31000S enumerated as ASIX AX88179 `0b95:1790` revision 0100. Both IDs are in the pinned SQ driver sources, in `asix_devices.c` and `ax88179_178a.c` respectively. The SQ 08 tests verified the [Plugable](#sq-08-with-the-plugable-at-power-on) and [StarTech](#sq-08-with-the-startech-at-power-on) separately alongside the Makerdiary on this hub. Later SQ 10 and SQ 11 tests used the StarTech. Photos and identifying labels remain private.
