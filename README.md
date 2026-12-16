<p align="center">
  <img src="cfw/overlay/etc/sq-unleashed.png" alt="SQ Unleashed in turquoise and gold pixel lettering on black" width="760">
</p>

<h1 align="center">SQ Unleashed</h1>
<p align="center">
  <strong>Custom firmware for the Hyperkin RetroN SQ</strong><br>
  <samp>SQ 12 &nbsp; ◆ &nbsp; UNIVERSAL + ETHERNET &nbsp; ◆ &nbsp; v1.0.0-rc.1</samp>
</p>
<p align="center">
  <a href="#press-start">▶ Press Start</a> &nbsp; · &nbsp;
  <a href="#player-one">Controls</a> &nbsp; · &nbsp;
  <a href="#stage-select">Systems</a> &nbsp; · &nbsp;
  <a href="#scoreboard">Test results</a> &nbsp; · &nbsp;
  <a href="docs/BUILD.md">Build guide</a>
</p>

Boot straight to RetroArch, explore five classic systems with six emulator cores, and play from a spare microSD. Pick up a controller and try **SQ Path**, a tiny original GBA game that doubles as a save test. After setup, you can play offline with the original wired pad.

> [!WARNING]
> **Leave the cartridge slot empty.** An earlier build [counted two writes to the internal reader](docs/SQ-HARDWARE.md#sq-08-on-the-replacement-card) despite a read-only mount. SQ 12 adds another layer of protection. Physical cartridge play and an independent before-and-after save comparison still block stable v1. Keep valuable games and flashcarts out of this test.

## Press Start

**[v1.0.0-rc.1](https://github.com/ryan-haver/retron-sq-cfw/releases/tag/v1.0.0-rc.1) is a source-only prerelease.** The GitHub ZIP cannot boot the console. [Clone the tag and build from verified inputs](docs/BUILD.md#check-out-the-source) or use a matching raw image you already have. The six-core build requires matching stock components and a verified local library image.

The checks below describe the SQ 12 reference image tested on hardware. A fresh build can have a different digest. Always verify it against its own sidecars.

| SQ 12 reference build | Expected value |
| --- | --- |
| Image | `RetroN-SQ-Universal-12-Ethernet.img` |
| Size | 286,720,000 bytes |
| SHA-256 | `ab8e6e56b3bf6ba665e07a580d26ec00259e0f83fbf657c30f4e022c1c64e675` |

1. **Back up first.** Keep your working system card untouched. Choose an expendable microSD. Writing the image erases that card. The physical tests used a 16 GB spare.
2. **Verify the image.** Keep the matching `.img.sha256` and `.img.json` beside it. Adjust the path below to your local file. This PowerShell command stops before disk selection.

   ```powershell
   $image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
   .\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly -ProvisionOnConsole
   ```

3. **Write and verify the spare.** Follow the [Windows installer guide](docs/FLASHING-GUIDE.md#let-the-sq-prepare-roms) or [flash the raw image with Etcher](docs/SQ-TEST.md#prepare-a-spare-card). Decline Windows format and repair prompts. Safely eject the card.
4. **Power on.** With the SQ off, insert the system card and connect the wired pad. Select HDMI, then switch on. Look for the boot logo for about three seconds, followed by the menu. Let Universal prepare the ROMS volume. Keep power steady and leave RESET alone for at least five minutes.
5. **Start a game.** Choose **Load Content → Start Directory**. Look for **SQ Hardware Check.sqtest** or **SQ Path.gba**. On a newly prepared card, use **Load Content → / → userdata → rom** for the built-in copies. Select **SQ Hardware Check** or **mGBA** respectively.

## Player One

<p align="center">
  <img src="docs/sq-check-example.png" alt="SQ Check example with nine buttons seen, R held and save marker 001" width="480"><br>
  <em>SQ Check · Amber means held. Green means seen. Aim for 12/12.</em>
</p>

| Action | What to press |
| --- | --- |
| Check stereo in SQ Check | <kbd>L</kbd> for a low tone on the left, then <kbd>R</kbd> for a higher tone on the right |
| Test saving | Press <kbd>Y</kbd> in SQ Check. Close the test, reopen it from History and compare the marker. |
| Collect your first diamond | In SQ Path, hold <kbd>→</kbd>. Hold <kbd>A</kbd> for speed. <kbd>B</kbd> takes you home. |
| Save a state or switch games | <kbd>Start</kbd> + <kbd>Select</kbd> opens Quick Menu. Use **Save States** or **Close Content**. |
| Finish a session | Close Content, then **Main Menu → Quit RetroArch**. Allow saves and shutdown to finish before powering off. |

**Continue later.** Use **History** to reopen the same file. Load a state with the core that created it. Back up saves before changing cards or firmware. A logo after Quit alone cannot confirm a clean unmount. See [saving, shutdown and recovery](docs/SQ-TEST.md#recover-reports-and-backups-on-windows).

## Stage Select

| System | Core | Try it with |
| --- | --- | --- |
| Game Boy · Game Boy Color | Gambatte | SQ Panel GB and GBC |
| Game Boy Advance | mGBA · gpSP · VBA-M | SQ Path. Start with mGBA and leave gpSP's dynamic recompiler off. |
| NES | FCEUmm | SQ Panel NES |
| SNES | Snes9x 2005 | SQ Panel SNES |

The [optional Panels and Motion tests](docs/SQ-TEST.md#test-from-the-controller) check rendering, input and save persistence. Add your own compatible games under `Roms` on the verified FAT32 **ROMS** volume while the SQ is off. [Follow the copy guide](docs/FLASHING-GUIDE.md#copying-content-and-testing). Game files and personal saves stay out of Git.

## Scoreboard

| Check | Evidence |
| --- | --- |
| **On the console** | [SQ 12](docs/SQ-HARDWARE.md#sq-12-comparison) reached the menu on two cold boots. All six cores launched. The pad registered 12 inputs, and test progress survived RESET and a power cycle. |
| **Save check** | The [powered-off card](docs/SQ-HARDWARE.md#sq-12-final-backup) matched all nine reports collected over Ethernet. All 11 save and state files verified, including SQ Path score 12 and SQ Check marker 006. |
| **Video** | RetroArch 1.16.0 starts by default, with 1.7.4 available for recovery. SQ 12 releases display buffers when returning to the menu. [Repeated launches](docs/SQ-HARDWARE.md#sq-12-menu-measurements) showed smaller memory losses than SQ 11. The video thread still dropped submissions during GBA play. |
| **Network** | USB Ethernet is built in. The paired SQ recovered after a cable outage. [Diagnostics](docs/SQ-ETHERNET.md) are off on ordinary cards. SSH permits specific checks and report export on an enrolled card. |
| **Still open** | Real-cartridge play and save protection, a virtual SSH pairing failure, and a timing-sensitive SNES save check in simulation. [Read the test record](docs/REMEDIATION.md). |

### Bonus round · Six ten-minute runs

On the second SQ 12 boot, each core completed a ten-minute session with the cartridge slot empty. Across **126 readings**, RetroArch’s resident memory stayed constant within each session. The menu returned to the same 23,340 KiB after each of the final five games. A separate NES run interrupted by the [cable test](docs/SQ-HARDWARE.md#sq-12-without-ethernet) is excluded.

| SQ Path at score 12 | Median distance in game pixels | Dropped video submissions |
| --- | ---: | ---: |
| mGBA | 89.7 | 19.76% |
| gpSP · dynamic recompiler off | 63.4 | 0.00% |
| VBA-M | 92.6 | 17.24% |

Each distance comes from three half-second **Right + A** presses starting at the same left edge. The camera showed less movement in gpSP even though its video thread reported zero drops. These counters cannot tell us the HDMI frame rate. Try **mGBA** first for SQ Path.

The [Motion tests](docs/SQ-HARDWARE.md#sq-12-motion-timing) confirmed controller movement in Gambatte, FCEUmm and Snes9x 2005. Still images confirmed both NES endpoints, but continuous tracking was unreliable during the repeat run. A normal Quit returned the logo. Diagnostics confirmed exit code 0, released saves, marker 006 and score 12.

### Trouble continuing?

- **Black screen** — Check the HDMI input, wait for startup and [preserve the reports](docs/SQ-TEST.md). Stop if the reader reports zero capacity. Never format an unfamiliar partition.
- **Missing games** — Verify the ROMS volume and its `Roms` directory. The fallback on the SQ is `/userdata/rom`.
- **Back to stock** — Finish the session, power off and reinstall the untouched original system card. Keep the test card for recovery.

## Developer menu

[Build SQ 12](docs/BUILD.md) · [Storage and boot](docs/ARCHITECTURE.md) · [Console test procedure](docs/SQ-TEST.md) · [USB and Ethernet](docs/SQ-USB-HUBS.md) · [Controller tests](controller/README.md) · [Change log](CHANGELOG.md)

The [stock-based recovery experiment](recovery/README.md) and [experimental board changes](experiments/kernel/sq-board.patch) are separate from the SQ 12 boot path.

The PC-controlled **Retro Controller Bridge** and the Pico-based **Retro Joypad Receiver** are independent projects. SQ Unleashed owns console mappings and acceptance tests. The [library transfer plan](docs/SQ-LIBRARY-PLAN.md) covers the proposed web interface and agent tools. No game upload service ships in SQ 12.

### Credits

SQ Unleashed builds on [Hyperkin's original SDK](https://github.com/hyperkin-game/hyperkin-gb) and [SiirRandall's RetroN SQ work](https://github.com/SiirRandall/sirrandall-hyperkin-gb). The included components retain their own license terms. See [Buildroot](buildroot/COPYING), [Linux](kernel/COPYING) and [U-Boot](u-boot/Licenses/README).

<p align="center"><samp>◆ &nbsp; SAVE YOUR PROGRESS &nbsp; ◆</samp></p>
