# RetroN SQ SD preparation and acceptance checks

**Leave the cartridge out for these tests.** The [bench record](SQ-HARDWARE.md#sq-08-on-the-replacement-card) documents unexpected reader writes. Use the supplied system-card games for acceptance checks.

For **`release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img`** use the [SQ 12 bench procedure](SQ-TEST.md). First-boot setup is exclusive to the Universal edition. Pass the same explicit `-ImagePath` when verifying and installing. SQ 01 failed to start video and SQ 02 could exit when switching GBA cores. Keep the older images for comparison and rebuilding.

The earlier three-core image reached the [RetroArch menu on one console](REMEDIATION.md#first-console-check) after an Etcher write. The Windows installer wrote and verified SQ 02 through SQ 05 on a 15,634,268,160-byte spare card. SQ 07 through [SQ 10 Universal](SQ-HARDWARE.md#sq-10-on-the-replacement-card) passed installer readback and an independent byte comparison on the 15,634,268,160-byte replacement card. Other drives and readers may behave differently. A real flash **erases every partition on the selected disk**.

## Before connecting a card

1. Preserve the original working card and an independent backup of your games, settings, saves and states. Check that the backup can be read. Use a separate spare card for initial testing.
2. Use a new build from [the current instructions](../README.md). Older images in the repository or in past releases may have the same filename and contain a first-boot formatter. Do not substitute them.
3. Keep the image, the repository, Python and the flash tools on a separate local drive. Use an installed Python 3.8+ and Windows PowerShell 5.1 or PowerShell 7 on Windows. Run the following from the repository root, without elevation.

```powershell
$image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly
```

The Standard default file is `release_output\usb-ethernet\RetroN-SQ-Standard-11-Ethernet.img`. Select Universal explicitly for SQ Hardware Check and the on-screen SSH pairing code. The tool verifies the exact byte count, both partition tables, pinned boot components, filesystem signatures, blank ROMS reservation and checksum. It requires the matching `.img.sha256` file or a separately trusted digest supplied with `-ExpectedSha256`. When `.img.json` is present it also checks the recorded component sizes and hashes. Use a trusted build. A checksum distributed alongside an image cannot establish who created it.

For a different build directory, point to the exact local file. Both commands below stop before hardware selection.

```powershell
$image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -WhatIf
```

## Let the SQ prepare ROMS

This optional path is for a **Universal** build on an expendable spare. It erases the selected card. Follow the identity checks and disk-specific confirmation under [Writing a spare card on Windows](#writing-a-spare-card-on-windows). Use the following commands **in place of** the normal install command there. Keep the matching `.img.json` alongside the image. The installer requires the Universal edition and its first-boot program in the build record.

```powershell
$image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ProvisionOnConsole -ValidateOnly
# After validating the image and identifying the backed-up spare, run as administrator
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ProvisionOnConsole
```

The installer keeps the compact GPTs, publishes the first MiB last, and clears the final 33 physical sectors plus any extra FAT setup area beyond the image. It reads the image and cleared areas back. This is a quick installation and old bytes outside the written areas can remain. On success, look for **Compact image and blank setup areas verified**. Safely eject the card. Windows can show an unformatted 68,599,296-byte partition until the SQ expands it. Decline format and repair prompts.

Leave the cartridge slot empty and follow the [first-boot checks](SQ-TEST.md#what-first-boot-can-change). After normal Quit, power down and verify the ROMS volume before copying any optional content or pairing files. If setup stops, save the reports and inspect the layout before trying to change anything. The normal FAT32 success message and PC formatting steps below apply only to the default path.

## Writing a spare card on Windows

Proceed only when you can positively identify the destination and accept losing its contents. Disconnect other removable drives, especially the original card and any backup media. Do not unplug or swap the reader or card during the operation.

1. Open an elevated PowerShell window in the repository root. Insert the spare SD card. Cancel any Windows prompts to format or initialize volumes.
2. Confirm the reader, capacity, device identity and disk number. The script accepts online, writable SD readers and USB readers reporting removable media. It requires 512-byte logical sectors, capacity of at least 1 GiB and less than 1 TiB, and an identifiable device. It rejects system, boot and clustered disks. An eligible device can still be the wrong one.
3. Use the same explicit `-ImagePath` you verified. In the new elevated shell, set the path again. Supply `-DiskNumber` only after checking the disk identity for this insertion. Otherwise choose the correct disk from the list.
4. Read the displayed disk details again. The exact phrase `ERASE N`, with the selected disk number in place of `N`, permits a destructive write. Any other response cancels it.

Before erasing, the installer compares the current device and existing partition layout with what it saw before confirmation. It checks the GPT disk identifier or MBR signature and the existing partition entries. An unreadable, inconsistent or changed layout stops installation. A blank RAW card has no partition identifiers. Two identical copies can also share every identifier. **Keep the same card in the same reader throughout the operation.**

```powershell
$image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image
```

Without `-ProvisionOnConsole`, the installer writes the verified image body and places a new backup GPT at the end of the actual card. It expands partition 6, preserves partitions 1–5, flushes and reads back the written bytes, then checks all six partitions against the plan. Only the verified sixth partition is formatted. The operation does not securely erase old data outside written regions.

Windows sometimes leaves an initialized disk with zero partitions after clearing it. The installer checks both Windows partition counts for an empty GPT or MBR. An empty MBR also requires an originally MBR-formatted target, a nonzero signature, the same reported layout immediately before writing and an independent check of sector zero through the exclusive disk handle. All four partition entries must be empty. If the installer stops, keep the card connected and recheck its identity and the error before retrying. Do not run a separate erase command.

If the reader shows zero **capacity** or `No Media`, it cannot supply the sectors needed for these checks. A full-capacity disk with zero **partitions** is a different condition. Preserve any card containing unsaved progress and use a separate backed-up card for a new install.

ROMS volumes up to 32 GiB use Windows FAT32 formatting. Larger ones require the matching local `scripts\flash\fat32format.exe` before any write. That optional executable is outside Git. The installer requires SHA-256 `d5320a127374af23139730f0d01aee8195e5fe15b63c35d48d80930abbf7f5cb`. Without it, use [on-console setup](#let-the-sq-prepare-roms) with Universal. There is no download, wildcard disk selection or alternate formatter on failure. The tool verifies the volume type, label and drive mapping before creating folders.

**Wait for the final readback and FAT32 success message.** If any step fails, the card may be incomplete. Keep it out of the console. Save the error, check that the reader is stable, revalidate the input and start over on a positively identified spare card. Never choose a partition by label or size alone. Never accept a prompt to format ext2 userdata.

## Copying content and testing

Use the drive letter confirmed by the installer. Copy games you own into the appropriate `Roms` subfolder on ROMS, such as `Roms\Nintendo - Game Boy`. The default cores are VBA-M, mGBA and gpSP. Empty system folders are organizational only. Eject the card safely.

A raw writer leaves the compact layout of six entries and an empty partition 6. The compact backup GPT sits short of the end on larger media. Standard and Hardware builds do not resize or repair a card. Only Universal can relocate this exact compact GPT and initialize ROMS on first boot. For any installed full-size layout, stop on a misplaced or inconsistent GPT, failed CRC or incorrect partition boundary.

`sgdisk -v` reports a separate alignment advisory for the **ends** of partitions 5 and 6. Their start sectors are aligned. The image deliberately retains the established end of userdata and extends ROMS through the last usable sector. The expected verification result includes `No problems found`. Do not change these boundaries to silence the alignment advisory.

Power the SQ through the rear USB-C port. Use one controller at a time in the front USB-A port.

- Plug the original wired controller directly into the SQ.
- For Bluetooth control from a PC, plug the paired [Makerdiary SQ Pad](../controller/README.md#accessories) directly into the SQ. The dongle needs USB power from the console.
- For Ethernet control, follow the [Radxa controller guide](../controller/README.md#accessories). Keep 5 V disconnected in both directions while the Radxa is on PoE.

Do not connect the SQ's front port to a PC host port with a passive cable. The [USB-IF cable guidance](https://compliance.usb.org/index.asp?Format=Standard&UpdateFile=Cables+and+Connectors) explains why a standard-A to standard-A debug cable must isolate the power line. For a first input check, note the selected row, press Down once and confirm Up returns to that row. Without a loaded core the first row can be Load Core.

| Check on hardware | Expected result |
| --- | --- |
| First power-on without a cartridge | One usable menu, responsive controller and stable video and audio |
| Open a GB/GBC and a GBA title | The selected core loads the game from ROMS without changing its contents |
| Save, exit cleanly and relaunch through the same method | Save data returns, including after a cold boot |
| Press reset during a game | One orderly stop followed by one new session with saves intact. If a safe stop cannot be confirmed, no replacement starts |
| Boot with one supported cartridge | Read-only detection. A verified named game can launch during the initial check. Delayed and untitled copies, and the verified EverDrive loader, stay in the library. |
| Missing or unreadable ROMS | Menu uses local `/userdata/rom` if ext2 userdata is valid |
| Missing or ambiguous userdata | UI refuses to start, with no automatic provisioning |

Menu sessions use shared filename-based save locations. Avoid duplicate game basenames in that workflow. A verified cartridge copy uses the same hash-qualified name for menu and automatic play. A fallback launch directly from the reader uses the older full-hash directory and can see different saves. Let the emulator finish saving before shutdown. See [cartridge limits](SQ-TEST.md#cartridge-limits) for the tested EverDrive behavior. Power off before swapping cartridges.

If a reset is refused, use the RetroArch menu to quit. Check `/run/retron/retroarch.log` and `/run/retron/exited` before trying again. A nonzero exit code, a pending `stop.request` without an exit, or a `sync.failed` marker means the save still needs attention. Do not keep pressing reset. The launcher keeps its latest bounded log in RAM. Collect it before power-off if troubleshooting.

To revert, power down, remove the test card and use the original untouched card. No boot-time recovery operation is required.
