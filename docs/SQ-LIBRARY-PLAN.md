# Later milestone for transferring games

**Planning only.** Keep the current firmware and key-only diagnostics unchanged. Start transfer work after the [core bench checks](SQ-TEST.md) pass on a recovery-tested card, including the reader write investigation, reset, save persistence, network reconnection and clean shutdown. Do not make playback depend on a network, a PC or a companion board.

## Two destinations on the SQ system card

Give each operation a visible destination, space estimate, expected file digest and confirmation. Never silently switch modes when space runs out.

Use content hashes for duplicate detection. The physical SQ 10 recorded [unreliable dates](SQ-TEST.md#recover-reports-and-backups-on-windows) in History. Never use a newer timestamp alone to replace a file. Keep a receipt on the paired PC with its own capture time and the SQ boot number.

| Mode | Destination | When it can write | Expected result |
| --- | --- | --- | --- |
| Test a game | A separate test folder under `/userdata/rom` on the verified ext2 partition `mmcblk0p5` | At the menu with no content running. Exclude cartridge copying, save activity, RESET, reporting and shutdown. | Import one small game without rebooting. Keep it available after restart until explicitly removed. Show the real free space on the 150 MiB partition and reserve space for saves, states, reports, the boot backup and pending copies. |
| Maintain the library | A platform folder under `/mnt/sdcard/Roms` on FAT32 `mmcblk0p6` | Only in an explicit maintenance session, with the frontend closed, all owners stopped and the normal read-only mount released. Verify the system card and partition again. | Add a batch with a per-file receipt. Flush, unmount, reopen read-only, check hashes and release the session before play or power-off. Keep ROMS read-only during normal play. |

The test folder is on the system card too. It persists across power-off. It is small enough to fill with a few large GBA files. Preserve at least the current 16 MiB archive reserve plus any other outstanding budget. Preview the total including temporary files. A move from test to library should copy and verify first. Leave cleanup as a separate user choice.

## Options to compare

| Interface | What the user gains | Costs and limits |
| --- | --- | --- |
| PC browser interface with a paired SQ importer | Recommended first network prototype. Drag in games, choose a mode, see progress, duplicates and receipts. A PC or Radxa can host the interface. | Needs a running companion and a new, narrowly scoped transfer service. The current SSH command list provides diagnostics only. Keep the web interface local to the PC by default. |
| Browser interface served directly by the SQ | Works from a phone or laptop without an always-on companion. Could ship as an optional part of an image. | Measure memory, CPU, startup, TLS and pairing costs on this kernel before shipping. Use a small static interface and a streaming receiver. Start only for an authorized session. |
| [WebDAV](https://www.rfc-editor.org/info/rfc4918/) over HTTPS | Convenient for file managers and batch copying. A PC gateway can translate a completed transfer into an import. | Expose a separate inbox only. File managers may send temporary names, renames and metadata. Import only after explicit completion. Test the actual Windows client before choosing this route. |
| SFTP or FTPS on a companion | Useful for existing transfer clients and scripted uploads. | SFTP would require a separate subsystem or service. The diagnostic SSH service deliberately has no file shell. Keep all clients behind the same import rules. Avoid ordinary [FTP](https://datatracker.ietf.org/doc/html/rfc2577#section-5), which sends passwords in clear text. |
| PC card reader | Fast initial library load and offline recovery, even if networking fails. | Power off after a confirmed Quit. Select the verified ROMS volume and copy files only. Keep image flashing and formatting out of this workflow. |
| Local MCP server for agents | A PC-launched [stdio server](https://modelcontextprotocol.io/specification/latest/basic/transports) can report status and free space, prepare a plan and verify a receipt. | Start with read-only tools. Later use a separate [human-confirmed import](https://modelcontextprotocol.io/specification/latest/server/tools) tied to the selected file hashes, target, card and session. Do not expose raw paths, shell commands, arbitrary URLs, keys, device nodes or a public listener. |

Implement one importer whichever interface wins. The PC can keep a catalog and queue while the SQ is offline. A queue must expire when the destination identity changes. Distinguish queued, transferred, verified and published so that a browser, agent or reconnecting client cannot mistake a partially received file for a playable game.

## EverDrive GBA Pro is a separate device

The [bench](SQ-HARDWARE.md#sq-08-on-the-replacement-card) saw a 32 MiB Boot1 loader. The SQ emulates the copied file. The internal BTE disk has never been shown to expose the EverDrive's microSD library. [Hyperkin describes the compatibility limitation](https://wholesale.hyperkin.com/pages/faq). Do not target that disk for uploads or firmware changes.

For an EverDrive library option, compare a PC reader or a companion with its own card reader, using the removed microSD from the powered-off cartridge. Treat that card as a distinct selection with its own backup, verification and safe ejection. Keep its firmware, system folders and saves out of the games importer. A direct route through the SQ cartridge slot would need a documented interface and independent hardware evidence before consideration. The [Krikzz manual](https://krikzz.com/pub/support/everdrive-gba/pro-series/ed-gba-pro-manual.pdf) describes the cartridge's own file browser and firmware menu.

Another candidate is [Krikzz EDLink](https://github.com/krikzz/edlink), a PC or Linux companion talking directly to the cartridge over its own USB connection. Krikzz's [GBA Pro firmware notes](https://krikzz.com/pub/support/everdrive-gba/pro-series/firmware/changelog.txt) describe launching small test games with v26.1026 and EDLink 1.0.0.3. A launch is not proof of persistent SD storage. Validate the hardware revision, supported power arrangement, file access and post-reboot persistence independently. Keep this path separate from the SQ's USB controller port and the BTE reader.

The cartridge update is deferred. In a later session compare the actual file with the [manufacturer's GBA Pro firmware directory](https://krikzz.com/pub/support/everdrive-gba/pro-series/firmware/), check Device Info on a system that runs the cartridge menu and follow the manual's EFU menu procedure there. A file named `recovery.efu` in the root can trigger emergency recovery at power-on. Never use that name for a routine update. No cartridge update is part of an SQ image or network transfer.

## Acceptance tests for a future prototype

1. Use SQ Path and a private test library. Verify the same console, selected partition, mount owner and free-space budget just before writing. Require an explicit session on the console. A normal image must start no transfer service. Keep the existing bench key restricted to diagnostics.
2. Start with raw GB, GBC and GBA files. Bound sizes and check headers. Use safe filenames with a digest suffix, detect name and save collisions and reject overwrites. Stage outside playback folders on the same filesystem. Reject archives, links and device paths. Never change existing saves, firmware or SSH configuration.
3. Stream with a byte limit. Read back and compare the SHA-256 before and after publication. Treat an identical hash as already present. Test interruptions before and after commit on disposable media. FAT has no journal. Never promise crash-safe publication solely because a rename succeeded.
4. Test a full card, disconnect, cancelled import, interrupted boot, concurrent RESET, unexpected card identity, existing game and recovery from an incomplete batch. On doubt, stop, preserve the original and show a recovery report. Never leave ROMS writable on return to gameplay.
5. On the physical console, relaunch from the menu and History, save, quit, cold-boot and verify the new game and old saves. Compare boot time, audio, frame pacing, memory and shutdown against a build with the service off. Keep the library and driver upgrade experiment separate.
