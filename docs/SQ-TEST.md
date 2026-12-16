# RetroN SQ 12 bench procedure

**Run without a cartridge.** The [SQ 08 bench run](SQ-HARDWARE.md#sq-08-on-the-replacement-card) counted two writes on the internal reader despite the read-only mount. SQ 12 retains the read-only loop device and counter checks. A physical cartridge test is still pending. Use SQ Check and SQ Path on the system card.

Use **`release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img`** for the [display cleanup test](REMEDIATION.md#sq-12-display-memory-investigation). It is a raw, 286,720,000-byte disk image. SQ 12 retains the bounded HDMI retry, USB Ethernet, the History fix, the [SQ Unleashed artwork](../cfw/overlay/etc/sq-unleashed.png), delayed cartridge backup, automatic release of the reader after copying, a fresh reader status after RESET and a guarded unmount on normal Quit. Keep a working system card unchanged. See the [hardware record](SQ-HARDWARE.md) for the results.

## Prepare a spare card

1. Use an expendable, backed-up microSD card and confirm its capacity and reader. Writing an image erases the selected disk. Disconnect other removable media. Keep the working SQ card and the EverDrive's own microSD away from the writer.
2. From the project root, verify the file without touching any disks.

   ```powershell
   $image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
   .\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly
   ```

   The December 15 SQ 12 build has SHA-256 `ab8e6e56b3bf6ba665e07a580d26ec00259e0f83fbf657c30f4e022c1c64e675`. Fresh builds can differ. Check their own sidecars.

3. Choose **one** writing method.
   - **Windows, setup on the SQ.** Keep the matching `.img.json` beside the image. Add `-ProvisionOnConsole` to the verification command and then follow the [compact write instructions](FLASHING-GUIDE.md#let-the-sq-prepare-roms). The installer checks the written image and the unused setup areas. Safely eject the card. Leave ROMS unformatted until the SQ prepares it. Test the first boot without the optional panels or SSH files.
   - **Etcher on a blank spare** exercises the same first-boot program. Select the raw `.img` above, confirm the exact card, flash and validate. Cancel Windows prompts to format or repair unfamiliar partitions. If Etcher reports an error, stop and check the selected file and reader.
   - **Windows, setup on the PC.** The [installer](FLASHING-GUIDE.md#writing-a-spare-card-on-windows) without that switch prepares the full-size FAT32 volume on the PC. Pass `-ImagePath $image` when following that guide. After readback succeeds, copy the supplied `release_output\sq-12\Roms` folder into the root of the verified ROMS drive. Decline any overwrite prompt. SQ Check and SQ Path also live in `/userdata/rom`. The four additional SQ Panels are in the supplied `Roms` folder only.
4. For a paired bench run, wait until ROMS is usable. On a raw install, quit normally and power down after the first boot before returning the card to the PC. Add only the missing `Roms\SQ Panels` directory if you want the extra tests. Then add the [two public configuration files](SQ-ETHERNET.md) after verifying ROMS. Skip them for an ordinary boot. Safely eject the card. With the console **powered off**, insert it in the SQ's system card slot. Keep the rear power cable in its usual position. For Ethernet use the front USB-A hub with the Makerdiary and one supported wired adapter. For a controller-only run plug the Makerdiary directly into the front port. Remove any cartridge while powered off.
5. Select HDMI on the monitor **before** turning the SQ on. Watch for the mint and gold SQ Unleashed logo, then the menu or game. The logo targets about three visible seconds on a cold boot. A slow storage check can keep it on screen longer. The READY report shows any extra time requested, up to three seconds. RESET skips this delay. If you miss it, the `START` report records `splash.log` and HDMI status. A successful draw alone cannot confirm visibility.
6. Keep power connected during setup. Leave RESET alone for the first five minutes. You can use the menu or play SQ Check in the meantime. On SQ 03 the reader appeared at 152 seconds and the verified copy finished at 265 seconds. Wait longer if copying is still in progress. If a blank screen persists, preserve the system card for read-only inspection. Power off before swapping cards.

Open **Information → System Information** to check the version and video context driver. The main menu footer may show help text instead of a version. **1.16.0** is the primary frontend. **1.7.4** is the recovery frontend. After the specific video failure seen on SQ 01, the launcher tries the older menu once and preserves the first error in the report. It does not relaunch the game. Record which version appeared before testing.

For a repeatable logo check with the Logitech BRIO, frame the monitor and run `powershell.exe -NoProfile -File .\controller\Get-SQScreen.ps1 -MeasureSplashSeconds 60` before power-on. Wait for the ready message. This mode samples the two logo colors without recording video. Check the screen as well. An incomplete transition or long gap can leave the duration unknown. See the [camera instructions](../controller/README.md).

## Startup clock

SQ 11 records the first clock reading and the kernel's RTC information before it attempts a correction. Check `clock_boot_unix`, `rtc0` and `clock_source` under Platform in START. A source of `build` is the image time floor for a console that started in 1970. If `clock_resumed_from` is present, compare it with the preceding boot's complete reports. A second cold boot should start later than that report. A source of `kernel` means the initial time was left alone. `unset` means the fallback did not set a usable time. An estimate cannot validate calendar-based games. Check progress in the game before choosing between save copies.

## What first boot can change

Only the **Universal** edition carries the expansion executable and opt-in marker. The default and Hardware editions have no automatic partition writer. On a raw Universal card, S21 verifies writable SD userdata and checks for the exact compact partition 6. It records an attempt on partition 5 before starting. The tool accepts only the fixed SD nodes, 512-byte sectors, 1 GiB to under 1 TiB, a zero-filled reserved partition and unused additional metadata areas. It requires exclusive access to the unmounted ROMS partition.

Since SQ 02, setup accepts two exact partition layouts. A raw write has both compact GPTs and a blank card tail. In the second layout, observed after SQ 01 booted, the GPT headers refer to the full card and the backup is also present at the physical end. The partition entries, protective MBR and original compact backup must still match the release byte for byte. An arbitrary relocated or modified table does not qualify.

Setup writes and verifies the new backup GPT before the primary, creates FAT32, and requests a kernel partition-length refresh. It leaves the loader and partitions 1–5 in place. The new ROMS volume uses `Roms` and five supported system folders. It includes the diagnostic and a small original GBA game. After setup the firmware mounts FAT32 read-only. Use a PC to add your own games.

A used card can have old data in the final sectors even after a successful Etcher write. Setup will decline if those sectors fail the blank check. It does not inspect or preserve arbitrary files in the space newly assigned to ROMS. **Only use an expendable card.** Setup never retries after an attempt, even after a power loss. An existing full-size installer layout bypasses setup. A refresh failure can require a full power cycle. For a refusal or incomplete setup, collect the report first and use the verified Windows installer on a backed-up spare. Do not edit the marker, repair the GPT or format a mystery volume.

## Test from the controller

Open **Load Content → Start Directory**. The starting folder is `/mnt/sdcard/Roms` on mounted FAT32 or `/userdata/rom` as a fallback. You can reach the latter from the filesystem root. The offline databases are under **Information → Database Manager**.

1. Open **SQ Hardware Check.sqtest** with **SQ Hardware Check**. Press and release each control separately. Amber means held, green means seen. Check that the count reaches 12. At a comfortable monitor volume, press L and then R two seconds apart. Listen for 440 Hz on the left, then 660 Hz on the right. Each lasts 0.75 seconds. Press Y once and note the save number.
2. Press **Start+Select** together, then release both. Open **Quick Menu → Save States → Save State** in an unused test slot. Once the test resumes, change the number with Y. Press **Start+Select** and choose **Load State** from the same slot. The earlier number should return. Press B to leave the Save States submenu, then choose **Close Content** from Quick Menu. Check the number again after restarting.
3. Open **Nintendo - Game Boy Advance → SQ Path.gba** with **mGBA**. The local fallback has `SQ Path.gba` at the top level. Hold Right to collect the first gold diamond. A moves faster. B returns home. The counter and short chime test gameplay, sound and saving. The screen should show square pixels without horizontal stretch. This original 4 KiB program carries no proprietary boot logo or BIOS.
4. Close Content and reopen the same file with **gpSP**. Verify the previous score, the A and B buttons and another score increase. Keep **Dynamic Recompiler** off. This slows gpSP but avoided the SQ 02 crash when switching cores. Repeat with VBA-M, then mGBA and gpSP again. The three cores share the battery save for this program. Use save states only with the core that created them.
5. After preserving progress and waiting for the cartridge result, close the game and open History. Tap physical RESET once. This restarts the frontend and checks the reader again. The monitor can go dark during the check. The menu should return. Reopen SQ Check and SQ Path from History to verify the marker and score. On SQ 05, if Quick Menu showed Resume but ignored directions after a History launch, pressing A once allowed navigation. Check the highlight before confirming any action.
6. Use **Close Content → Main Menu → Quit RetroArch** after the late report and any pending copy. The screen can go dark or show the earlier SQ Unleashed frame. Neither confirms a clean unmount. Allow time for saving, the exit report and a normal unmount of verified userdata before switching power off. An unmount can be skipped if the partition is busy. Never pull a powered card. Check persistence again after a cold boot.

**Display check on SQ 12.** The return from Close Content can briefly blank the monitor. Wait for a visible menu. [Record available memory before and after each reload](SQ-ETHERNET.md#compare-returns-to-the-menu). Use the same panel and HDMI mode within a series. See [the SQ 12 results](SQ-HARDWARE.md#sq-12-menu-measurements) for a baseline. Repeat the NES series over a longer interval to check for continuing growth. After a series of launches and closes, check for `flag recovery.log` in SSH status and for a FAULT report before pressing RESET. A fresh menu can mean recovery after a crash. Preserve any report before trying again. For the cable comparison, unplug only Ethernet with SQ Check running, confirm NO LINK and a changed marker, then close and reopen from History. Reconnect the cable and try the same SSH pairing. Record any recovered display modes or video failures from the report viewer. Leave the HDMI cable alone.

**Optional SQ Panels.** In Start Directory open **SQ Panels**. Open each file twice, choosing **Close Content** between launches. Each has a distinct name and uses its own 8 KiB test save. A fresh save shows FIRST and reopening shows SAVED. The tests produce a still picture and no audio. If a previous test save exists, SAVED can appear immediately. Leave existing saves alone.

| File | Core | Expected label |
| --- | --- | --- |
| `SQ Panel GB.gb` | Gambatte | GB |
| `SQ Panel GBC.gbc` | Gambatte | GBC |
| `SQ Panel NES.nes` | FCEUmm | NES |
| `SQ Panel SNES.sfc` | Snes9x 2005 | SNES |

To recreate these optional files on the PC, run `python -IB scripts/build/sq_patterns.py "SQ Panels"` from a checkout with a fresh destination. Copy the resulting folder under `Roms` on the verified system card only. Each file is an original diagnostic. The [automated ARM check](../tests/smoke_arm.py) verifies each badge against the rendered pixels and checks each save across two runs.

**Optional SQ Motion.** Finish the SQ 11 and SQ 12 comparison with the original panels first. For a separate controller test, [generate four new programs](../scripts/build/sq_motion.py) in an empty working location with `python -IB scripts/build/sq_motion.py "SQ Motion"`. They use the same core choices as the table above, have distinct save names and produce no sound. The separate PC bundle is under `release_output/sq-motion`. For a future test on a backed-up system card, copy only its `SQ Motion` folder into `Roms` on ROMS. Leave existing files and the cartridge slot alone.

The [first SQ 12 simulation](REMEDIATION.md#sq-12-offline-results) reached 14 for GB, GBC and NES. The SNES save failed validation even though the native tests passed. Record both the badge and the exact position if a run differs. Keep the save for comparison. On [physical SQ 12](SQ-HARDWARE.md#sq-12-second-cold-boot-and-movement), all four programs restored their positions. For a numeric movement trace use the optional [fixed BRIO method](../controller/README.md#measure-movement-on-the-sq-motion-rail).

1. Start a file. A fresh save shows FIRST and a robot at 0. Hold Right to reach 14, then Left to return to 0.
2. Move to a recognizable nonzero tick, release the pad and remember the position. Choose **Close Content**. Reopen the same file from History. Check both the AGAIN badge and the position.
3. Repeat with the other systems. Include `--test-saves` when [reviewing the backup](#recover-reports-and-backups-on-windows). AGAIN means the program recognized its prior launch. A bad position or complement falls back to 0, so the badge by itself does not prove the position survived.

**History check.** After playing SQ Path, close it, then reopen the top History entry with Run. Press and release Start+Select. Starting on Resume, press Down twice. Close Content should be highlighted immediately. Check the highlight before pressing A. Repeat with SQ Check. The expected behavior is the SQ 06 fix. Record a failure if A is needed first. Record which core and launch path you used.

On a paired diagnostic card, check `LAN READY` in SQ Hardware Check. Hold Select alone for one second to reveal the current host code and address. Use the [bench client](SQ-ETHERNET.md) to verify status, export reports and confirm `exit 0` with `userdata RELEASED` before powering down. The reader can take more than five minutes. Wait for a complete result before RESET or Quit.

For a longer test, [measure a running core](SQ-ETHERNET.md#measure-a-running-core) from the paired PC. Record the starting score, any visible or audible interruptions, and the score after reopening the game. Keep each core's results separate.

![Example of the SQ Check program with nine controls seen and R held](sq-check-example.png)

This image is an example rendered by the diagnostic with simulated inputs. The small green line summarizes the last completed reporting phase. It refreshes every two seconds during play. The monitor on the bench went dark briefly when switching between the menu and a program. Allow time for the picture to return before sending more commands.

| Indicator | Meaning |
| --- | --- |
| `ROMS OK` or `LOCAL` | The read-only FAT mount was verified, or the system fell back to local storage. |
| `LOG OK` | The late report reached the SD card and sync completed. `WAIT` means it has not been confirmed yet. |
| `KERNEL OK` | The saved 8 MiB kernel partition matches the pinned reference. `WAIT` can occur during capture. `CHECK` needs investigation. |
| `CART NONE` | No reader at the last completed probe. A delayed probe can still change this result. |
| `CART EMPTY / CHECK / MULTI` | No supported nonempty game, incomplete or failed verification, or more than one game. Inspect the report. |
| `CART LOADER` | The known 32 MiB EverDrive Boot1 loader is backed up. Automatic launch is suppressed. |
| `CART COPIED / READER` | Verified local copy or direct use of the read-only reader. Delayed and untitled copies never start a game. |

With the cartridge out, expect no game to start and no cartridge mounted. A physical reader with no game may show EMPTY. Treat `CART CHECK` or a write warning as a reason to stop and review the reports. Keep the reports from before and after RESET. An EXIT timestamp earlier than RESET describes the previous session. Confirm the final exit separately after Quit.

Only press RESET after the game has closed and the cartridge check has finished. Never swap the cartridge or system card with the power on. If a USB device stops responding, preserve the reports before changing the setup.

## Recover reports and backups on Windows

Turn the SQ off and move its system card to the PC reader. Cancel all format and initialization prompts. Use an elevated PowerShell session if Windows requires it for raw read access. Inspect disk numbers again for this insertion.

**Check capacity before trying to read.** If the reader is absent, says `No Media` or reports zero bytes, stop before the disk-number prompt. A drive letter alone does not mean the card is readable. Check the card seating and, if present, the SD adapter. Try a known working reader with a direct microSD slot. If the expected capacity never appears, set the card aside. Formatting, initializing, repairing or reflashing it would risk the only copy of the last session. Keep using the most recent verified backup.

```powershell
Get-Disk | Format-Table Number,FriendlyName,BusType,Size,OperationalStatus,IsBoot,IsSystem
# Set this to the actual removable reader number only after checking the list.
$cardNumber = Read-Host 'SQ card disk number'
python -IB scripts/device/read_sq_reports.py --disk $cardNumber --with-boot --with-library
```

For the first powered-off read of a Universal card prepared on the SQ, add `--check-expansion <whole-card-bytes>` to the command above. Use `(Get-Disk -Number $cardNumber).Size` for the exact count. For example, the SQ 11 spare measured 15,634,268,160 bytes. Use `--check-expansion 15634268160` only for that capacity. The read-only check runs after the exports. It requires the SQ's one-time success record, both expanded GPTs, the FAT32 boot and information sectors, initial allocation entries and original data for SQ Check and SQ Path. Check the names and files in Windows as well. The check targets the freshly provisioned layout. A PC-prepared, edited or reorganized FAT volume can fail it even when usable. Never treat failure as permission to repair or erase the card.

The tool opens the source **read-only**. It validates both GPTs and the SQ ext2 layout, creates a new timestamped folder in `archive\sq-reports` and leaves previous exports alone. To read an existing full card backup file use `--image <file>` instead of `--disk`. For reports alone omit the optional flags. A new, unbooted image has no reports. If the kernel archive is missing, the earlier text export remains available. Check the last `late` report for the reason.

For a **private recovery copy**, add `--with-userdata` to the same command. It reads the 150 MiB logical ext2 filesystem in partition 5 and verifies the compressed PC copy by decompressing it. Keep `userdata\userdata.ext2.gz` and `userdata\manifest.json` together. The manifest records both sizes and SHA-256 digests. If the manifest is missing, the copy was not verified. This can include settings, personal files and remnants in free blocks. Keep it off shared drives and out of releases. The copy excludes ROMS, the partition tables and the rest of the system card. Never flash it as a disk image.

The reader prints the ext2 status from the card. **Marked clean** describes the superblock on this read. It does not prove the cause of an earlier shutdown, the integrity of each file or the health of the card. A later boot can change this flag. **Clean unmount unconfirmed** or **error flag set** warrants preserving a copy before any further tests.

To review an export without the card, use the folder printed by the reader. It must contain `SHA256SUMS.txt`.

```powershell
$reports = Read-Host 'Path to the exported reports folder'
python -IB scripts/device/review_sq_reports.py $reports
```

### Verify a saved userdata backup

After a card export with `--with-userdata`, disconnect the card and run the following command on the PC. Include `--with-library` when taking the original export to allow a file-by-file comparison of saves, states and any cartridge copies.

```powershell
python -IB scripts/device/review_sq_reports.py $reports --check-userdata
```

The viewer checks both SHA-256 values and sizes, restores the 150 MiB volume in memory and reopens the reports from that copy. It compares them with the exported text, validates the stock boot copy when present and compares the separate library manifest and every listed file when available. The viewer also compares free block and inode counts in each allocation bitmap with the group descriptors and superblock. It needs enough PC memory for the volume and any large files being compared. It leaves the backup untouched.

Earlier bench sessions kept `userdata.ext2.gz` and its manifest in a separate backup folder. Use `--userdata-from "path\to\backup"` in place of `--check-userdata` with the matching report directory. A mismatched count fails the check even if the viewer can recover all exported files. Preserve the original, including the manifest. These comparisons cover selected files and allocation totals. A full filesystem test still needs a tool such as `e2fsck -fn` on an independent, unmounted copy.

The [viewer](../scripts/device/review_sq_reports.py) checks the text file hashes, names, boot numbers and phase headers before displaying a summary. It keeps old rotation slots separate, counts repeated EDID messages within one snapshot and reports a recovery attempt only when the logs recorded one. HDMI connection, audio configuration and a USB ID alone cannot establish a visible picture, audible output or working controls. The checksums can catch accidental changes. Keep the original export private.

To check a [network export](SQ-ETHERNET.md) against this powered-off card export, use the final SSH snapshot taken after Quit. The comparison works on saved folders and needs no network or administrator access.

```powershell
$remote = Read-Host 'Path to the final SSH export from that boot'
python -IB scripts/device/review_sq_reports.py $reports --compare-ssh $remote
```

Repeat `--compare-ssh <folder>` for each boot to check, up to four. The viewer verifies each manifest and matches every phase and byte of the selected boots. It exits with an error for missing, changed or duplicate snapshots. Only selected boots are compared. A match confirms the reports agree. Check the exit status, saves and filesystem separately.

**Preserve interim evidence.** When testing RESET, export reports to a separate new folder once the menu returns and RESET is recorded. The next normal Quit replaces the previous EXIT within that boot. On the [first physical SQ 10 run](SQ-HARDWARE.md#sq-10-cable-loss-and-hdmi-recovery), only the earlier EXIT recorded a successful nine-wait display recovery. Use the final export after Quit for `--compare-ssh`.

```powershell
$interim = Read-Host 'Path to the snapshot taken after RESET and before Quit'
python -IB scripts/device/review_sq_reports.py $reports --compare-ssh $remote --reset-snapshot $interim
```

The optional RESET check requires START, READY, LATE, RESET and EXIT in both snapshots, with the same phase set and identical bytes outside EXIT. The two EXIT uptimes must fall on opposite sides of RESET. Earlier display events are labeled separately. If the phase sets differ, review the interim folder on its own and check why they changed.

Add `--memory` to show the kernel's memory counters in KiB for each snapshot in uptime order, including the earlier EXIT when available. This works on saved reports without a network connection. SQ 12 also records when the display driver runs its buffer cleanup. Each snapshot includes a limited window of the log. Earlier lines can be missing and adjacent windows can overlap. Do not add their message counts together. Compare the [same idle menu on the live system](SQ-ETHERNET.md#compare-returns-to-the-menu) to check for memory loss during play.

Use `--video` for [threaded video counts](SQ-HARDWARE.md#video-submissions-on-sq-10-and-sq-11) from known SQ tests. The viewer matches the original diagnostic's runtime path with the next video shutdown. It skips incomplete, ambiguous and unrecognized entries. The log can lose earlier tests as it fills. Keep the SSH snapshot taken after RESET and pass `--reset-snapshot` when viewing the final reports. Different snapshots can repeat the same interval, so compare them separately.

For a card export made with `--with-library`, add `--test-saves` to check the saved values against the screen. You can also run this check by itself.

```powershell
python -IB scripts/device/review_sq_reports.py $reports --test-saves
```

The viewer checks sizes and SHA-256 values for the named test files in the local library manifest. It shows the current SQ Check marker, the marker and control count at the time of the slot 0 save, the SQ Path score and each panel's FIRST or SAVED status when present. For SQ Motion it also checks the system tag, badge, position and complement. Compare the list with the tests you actually ran. Missing individual tests are skipped. An export with no diagnostic saves fails this check. The command leaves the card alone and makes no network requests. SSH exports alone do not contain saved games.

For a `--with-library` export containing a cartridge copy, check its bytes against the manifest and any retained archive messages. Run this on the PC after the readback.

```powershell
python -IB scripts/device/review_sq_reports.py $reports --check-archives
```

The check reads only the archived ROMs and cartridge battery snapshots in the library, skips local gameplay saves and verifies each battery folder has a matching ROM. It counts repeated log entries for the same size and SHA-256 once. A message can rotate out of the reports. Compare the number of confirmed hashes with the total. An absent archive, a changed file or a logged hash with no matching copy fails this optional check. This establishes the integrity of the exported copies. It cannot measure changes on the original cartridge.

**Check the clock before comparing saves.** The physical SQ displayed 1970 dates in History even with Ethernet working. The card reader warns if the ext2 mount or write time falls in 1970. This is independent of the clean flag. Keep both copies until you compare the actual progress. Use the boot number and uptime to order reports and the PC's UTC capture time to date a backup. The reader never changes the clock or the card.

The viewer also flags system SD controller, I/O and filesystem errors found in the kernel section. It separates `mmc0` and `mmcblk0` from the cartridge reader. The reports are bounded snapshots. Silence in the log cannot rule out an SD failure.

- `START` records the pre-setup system, `READY` follows emulator launch, `LATE` runs approximately 25 seconds after the kernel-copy step, and `EXIT` follows a frontend exit. Optional `CART` records a delayed reader attempt, `RESET` records the result after a service restart and `FAULT` preserves the failed session before a recovery attempt. Four rotating boot slots hold at most one file per phase. Check the boot number inside each file. An older phase can remain if a later boot never reached it.
- Reports cover board identification, CPU, memory, SD and flash devices, USB paths, controller IDs, display modes, audio, mount results and selected kernel and emulator messages. They are bounded below 128 KiB per file. The logger skips low-space cards. Treat reports as private because selected messages can still contain game names or local file paths.
- `--with-boot` retrieves the single verified `SQREPORT/SQBOOT.IMG` produced by the OS from SD partition 3. It extracts the compressed and uncompressed kernel, kernel configuration and device tree with hashes. This is the kernel stored on the boot card. Live memory, credentials, silicon fuses, arbitrary disks and any unverified onboard flash are outside the capture.
- `--with-library` retrieves hash-qualified GB/GBC/GBA archives, separate cartridge save snapshots, and supported local saves and states. The manifest contains the original relative names and SHA-256 hashes. Keep the export private.

## Cartridge limits

For a future controlled test, use a disposable test fixture before any valued cartridge. SQ 11 and SQ 12 require the internal USB identity, a verified read-only loop mapping and zero recorded writes on both the partition and its backing disk. They refuse to fall back to mounting the underlying reader directly. Look for `Read-only loop verified. Reader writes zero before copy`, `Read-only reader mount released` and `Reader writes zero after release` after a copy. If running directly from the reader, check after closing the frontend. Missing records leave the result unconfirmed. Disk counters reset when a device re-enumerates. They cannot prove the physical cartridge is unchanged.

The report viewer now prints both counts when it can identify a single internal partition. Missing, repeated or malformed counter rows are marked unconfirmed. A valid nonzero reading still raises a warning when another row disagrees with it. Do not add the disk and partition counts or sum repeated snapshots. A write warning, isolation failure or unconfirmed release ends the cartridge run. Preserve the reports and system card before retrying.

**Selecting a test cartridge.** Prefer an expendable ordinary GB, GBC or GBA cartridge with no valuable save. Use a separate reader to record ROM and save hashes before and after if one is available. Keep the original copies. Record the first detection, any delayed backup and the local launch independently. The controller and network tests need only the system card.

The EZ-FLASH OMEGA Definitive Edition is a later compatibility option. Its [standalone mode](https://www.ezflash.cn/omegade-en.pdf#page=13) can present the first NOR game without the microSD when configured for Mode B link operation. The [manufacturer's save warning](https://www.ezflash.cn/omegade-en.pdf#page=1) describes a possible overwrite when switching modes with pending save data. A spare microSD alone does not isolate the cartridge's onboard save memory. Keep the switch and contents as they are for now. Operation on the SQ is unverified. The bundled [SQ Path](../cfw/hardware/sq_path.c) is an emulator test without a vendor boot logo and has not been validated as a standalone cartridge.

After an empty startup probe, Hardware and Universal watch the internal USB path for the specific BTE reader and its first partition every five seconds for up to five minutes after `LATE`. A copy already in progress may take longer. The late operation backs up a single verified game and matching save snapshots. It leaves the running menu, game and active saves alone. An automatic GBA launch during startup or RESET uses mGBA. The exact Boot1 digest identified in the [bench record](SQ-HARDWARE.md) is excluded from autoplay. A matching filename alone never triggers the exclusion.

SQ 04 showed the literal filename `.gba` on the EverDrive reader after reporting `CART EMPTY`. SQ 05 checks for `.gb`, `.gbc` and `.gba` without titles, including mixed case. Zero bytes give EMPTY when no other game is present. A declined copy gives CHECK. A verified copy is stored as `Game [digest].ext` and is never associated with a battery file or launched automatically. The exact loader hash still gives LOADER. Multiple candidates give MULTI.

The internal reader must expose a readable FAT volume and one plausible game. [Hyperkin explains why EverDrive cartridges generally do not work on the SQ](https://wholesale.hyperkin.com/pages/faq). An enumerated USB disk alone does not establish access to the EverDrive menu or its microSD. The scripts request a read-only mount and do not request a format or repair. SQ 08 showed that this alone does not guarantee zero writes. Defer all cartridge tests until the reader is isolated and validated.

For a single supported game the launcher checks header arithmetic, verifies the SD copy by SHA-256 and uses a name containing 12 digest characters. The archive and automatic launch share saves by that name. Older hash-directory saves take precedence via the original direct-launch path. The archive reserves space for game saves and leaves an existing copy alone. Matching `.sav` or `.srm` files up to 1 MiB are copied separately. A single compatible, non-RTC GB/GBC raw battery file can initialize a missing local save, following the [Game Boy cartridge header definitions](https://github.com/gbdev/pandocs/blob/master/src/The_Cartridge_Header.md). Existing progress is preserved. GBA and ambiguous battery formats remain snapshots. Cartridge writeback and hot-swapping during gameplay have not been established.
