# SQ Unleashed USB Ethernet

SQ 11 and SQ 12 include wired IPv4 support by default. A missing cable or an unanswered DHCP request does not hold up the menu. SSH and live status are disabled on ordinary cards. Use the Universal or Hardware edition for the pairing screen. [SQ 11 passed on the physical console](SQ-HARDWARE.md#sq-11-on-a-separate-16-gb-spare). [SQ 12 paired on the physical console](SQ-HARDWARE.md#sq-12-comparison) with the StarTech USB31000S. The [separate virtual pairing failure](REMEDIATION.md#sq-12-offline-results) remains open.

## Connect it

```
SQ rear USB-C  ←  normal SQ power supply
SQ front USB-A →  USB hub with USB-A host cable
                   ├─ SQ pad or Makerdiary gamepad receiver
                   └─ built-in RJ45 or USB Ethernet dongle → DHCP router
```

Windows and the [physical SQ 08 tests](SQ-HARDWARE.md#sq-08-with-the-startech-at-power-on) confirmed both adapters through a [UGREEN CM219 hub](https://www.ugreen.com/en-au/products/au-25851). Use either the [Plugable USB2-E1000](https://plugable.com/products/usb2-e1000) or the [StarTech USB31000S](https://sgcdn.startech.com/005329/media/sets/USB31000S_Manual/USB31000S.pdf#page=8) alongside the Makerdiary. Connect only one adapter at a time. Use the usual SQ rear supply. The front port's current limit is unknown. If the pad or adapter keeps disconnecting, stop the run. Try a suitable self-powered hub that [does not feed power back through its host cable](https://usb.org/sites/default/files/USB-IFTestProc1_3.pdf#page=113). Leave unverified auxiliary power inputs disconnected.

Use a trusted, preferably isolated IPv4 LAN with DHCP. The PC and SQ must be on the same private subnet. Internet access is optional. The stock 4.4.159 kernel predates the [currently maintained kernel series](https://www.kernel.org/releases.html) and lacks Netfilter. Leave inbound port forwarding off. There is no interactive shell, file server or background internet probe. This build disables RetroArch remote commands, remote gamepad access, public netplay announcements, automatic NAT traversal, on-demand thumbnail downloads and automatic archive extraction. It hides the inherited HTTP updater menus. The core directory is read-only.

## Try the image

1. Verify the separate image. This command performs no card writes.

   ```powershell
   $image = '.\release_output\sq-12\RetroN-SQ-Universal-12-Ethernet.img'
   .\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly
   ```

   The December 15 SQ 12 build is 286,720,000 bytes with SHA-256 `ab8e6e56b3bf6ba665e07a580d26ec00259e0f83fbf657c30f4e022c1c64e675`. The [SQ 11 reference](REMEDIATION.md#sq-11-validation) has a different checksum.

2. Follow the [spare-card procedure](SQ-TEST.md#prepare-a-spare-card) with **this image**. Flashing erases the selected card. Preserve the known-good card. Etcher and the Windows `-ProvisionOnConsole` option can use Universal first-boot setup. Wait for that setup and verify FAT32 before adding public enrollment files. For a PC-prepared card, the matching `Roms` folder is next to the Ethernet image. SQ Check and SQ Path also live in `/userdata/rom`.
3. With the console off, leave the cartridge slot empty. Connect one controller through the hub, plug the Ethernet cable into the router and power the SQ from the rear. Confirm the SQ Unleashed logo, menu and controller still work.
4. Open **SQ Hardware Check.sqtest** using **SQ Hardware Check**. The lower right shows the current link or last test result. At **LAN READY**, hold **X** alone for two seconds on the original wired pad. The Makerdiary limits each press to one second. From a paired PC use `python -I -B scripts/device/sq_connect.py test-link` for the same test, then check `status`. **TCP OK** means the SQ resolved `example.com` and established a TCP connection on port 443. The check sends no application data. It does not verify a TLS certificate, sign into a service or prove that every internet destination works.
5. Unplug just the RJ45 cable. Check that the pad still responds. Reconnect and repeat the test. Some adapters cannot report cable state. For a separate dongle, unplugging and reinserting that dongle should clear the lease and start a fresh one. Leave the hub and pad attached.
6. Allow at least 30 seconds after the menu appears for the late snapshot. Allow five minutes for the internal reader check before RESET or Quit. Use **Close Content → Quit RetroArch** after testing and allow saves and the exit report to finish. Follow [read-only report recovery](SQ-TEST.md#recover-reports-and-backups-on-windows). The viewer shows numeric front USB vendor, product and revision IDs, including devices without drivers. Keep the export private. For troubleshooting, share just the `USB Ethernet` summary lines and which devices were plugged in.

| SQ Check | What to check |
| --- | --- |
| STARTING / DRIVER ERROR | Modules are loading or one failed. Check `load_failed` in the report. |
| NO ADAPTER | No supported front network interface. Check hub power, upstream cable and USB IDs. Try a separate dongle. |
| NO LINK | The driver attached. Check the RJ45 cable, switch and link LEDs. |
| DHCP WAIT | The interface has carrier. Check that the router offers IPv4 DHCP leases. |
| NO ROUTE / NO DNS | A local IPv4 address is present. The lease lacks a usable gateway or DNS server. |
| LAN READY | Address, default route and DNS settings applied. Use wired X or the paired PC for the optional test. |
| TESTING / TCP OK | The test is running or the last DNS lookup and TCP connection succeeded. |
| DNS FAIL / TCP FAIL / TIMEOUT | Check DNS, firewall, captive portal or router connectivity. A blocked test destination can also cause failure. Hold X to retry. |

## Pair one diagnostic card

Use Windows OpenSSH and Python 3.13 or newer. In PowerShell at the repository root, run the following once, replacing the example address with this PC's Ethernet IPv4 address. The command refuses to overwrite an existing pairing directory. Reuse it for this PC if it already exists and the configured address is unchanged.

```powershell
$pc = '192.168.1.20'   # example only
python -I -B scripts/device/sq_connect.py prepare $pc
$pairing = Join-Path $HOME '.ssh\retron-sq-bench'
```

The PC stores a dedicated passwordless Ed25519 key in that private directory. Protect it under your account. Never copy `id_ed25519` to the card, project, reports or a shared drive. With the **correct ROMS partition** mounted after installer verification, copy only `SQ-LIVE.TXT` and `SQ-SSH.PUB` into the root of ROMS. Keep the two files out of distributed images. If using Etcher, let the SQ finish provisioning a blank spare and return the powered-off card to the PC before enrollment. The card needs a readable ROMS volume at boot.

| Files on ROMS | Behavior on next cold boot |
| --- | --- |
| Neither, or public key alone | Wired DHCP only. No bench listener or status sender. |
| `SQ-LIVE.TXT` only | One-way advisory UDP status to the configured PC on port 39307. |
| Both validated files | Also enables key-only bench diagnostics on TCP 2222 for that PC on the front adapter. |

To turn off both features, move the two files off the powered-down card in a PC reader and cold boot. If the PC's address changes, preserve the dedicated key. Create an empty local folder and use `python -I -B scripts/device/sq_live.py prepare PC_IP --output .\NEW_FOLDER\SQ-LIVE.TXT`, substituting the current IPv4 address and the folder name. Keep the exact filename. Back up the old `SQ-LIVE.TXT` and update both the PC pairing folder and the card’s ROMS root with the new file. Verify they match before the next boot. A stable DHCP reservation for the PC simplifies this.

1. Open **Load Content → Start Directory → SQ Hardware Check.sqtest** with **SQ Hardware Check**. Confirm the link status. `SSH WAIT USE PAD` means setup is pending. Use the pad normally while the kernel gathers randomness.
2. At `HOLD SELECT SSH`, hold **Select alone** for a second. The SQ shows an address and four groups of hex digits for ten seconds. Repeat if needed. Use the SQ's address and the 16 digits without spaces. The example values below must be replaced.
3. Run `pair` once per cold boot. A fresh host key stays in RAM. The helper obtains its public key without using the client key, matches the displayed code, then uses a pinned host entry for authenticated commands. A mismatch stops pairing. Check the physical screen again. Do not disable host verification.

```powershell
python -I -B scripts/device/sq_connect.py pair 192.168.1.21 0123456789ABCDEF
python -I -B scripts/device/sq_connect.py status
python -I -B scripts/device/sq_connect.py inputs
python -I -B scripts/device/sq_connect.py progress
python -I -B scripts/device/sq_connect.py reports
python -I -B scripts/device/sq_connect.py export .\archive\sq-reports\sq08-first-check
python -I -B scripts/device/review_sq_reports.py .\archive\sq-reports\sq08-first-check
```

Use a new private directory for every export. Exports verify hashes, boot number, phase, size and end markers. Repeat if a report changed while reading. Reports can include identifying details. The raw kernel, cartridge image, saved games and full userdata backup still require the [card reader](SQ-TEST.md#recover-reports-and-backups-on-windows).

Keep the last SSH export after Quit. After reading the powered-off card, [compare its reports](SQ-TEST.md#recover-reports-and-backups-on-windows) against that export with `review_sq_reports.py --compare-ssh`. For a RESET test, also save a separate export right after the menu returns and the RESET report appears. Pass it as `--reset-snapshot` to preserve the earlier session's display results in the summary. The next Quit replaces EXIT on the card. The [SQ 10 test](SQ-HARDWARE.md#sq-10-cable-loss-and-hdmi-recovery) captured a display retry this way.

| Fixed command | Result |
| --- | --- |
| `status` | Boot, uptime, reader, link, frontend and loaded core where available, exit and unmount state |
| `inputs` | USB IDs on the front bus and Linux input device capabilities |
| `progress` | Saved SQ Check marker, test state presence, SQ Path score if recognized. Close Content before checking a new save. |
| `reports` and `report-start`, `report-ready`, `report-late`, `report-cart`, `report-reset`, `report-fault`, `report-exit` | Index or one completed report from this boot |
| `test-link` | Request the same optional DNS and TCP check as the two-second X hold. Read `status` again for the result. |

On SQ 11, `status` also reports the startup time source (`clock kernel`, `clock build`, `clock report` or `clock unset`). Build and report times are estimates. Look for `available_kib` (system memory available), `frontend_kib` (resident frontend memory), `cpu_khz` and `gpu_hz`. These are individual samples. Unsupported readings are omitted. Use the same game, core, input and launch state to compare runs. A sampled CPU frequency cannot establish game speed.

SQ 12 adds optional readings to the same command. `shared_kib`, `anonymous_kib`, `cached_kib` and `unreclaimable_slab_kib` come from the kernel's shared, anonymous, cached and unreclaimable slab page counts. `cma_free_kib` and `swap_free_kib` are remaining pool sizes. `frontend_virtual_kib` counts mapped address space, including pages that may be absent from RAM. Some categories overlap. Compare their changes independently. They cannot identify the owner of a particular buffer.

Starting with SQ 10, `flag recovery.log` indicates the launcher has tried recovery during the current session. It can appear alongside `frontend retroarch` if a fresh main menu is running. Check `reports` and preserve any FAULT before RESET. The frontend and core fields are omitted if the saved process start time no longer matches. The flag can clear after a restart while a FAULT remains available for this boot.

The diagnostic account runs as UID/GID 727. It has no password login, root login, terminal, forwarding, arbitrary paths or general commands. Use the [Makerdiary](../controller/README.md) to operate menus and the BRIO to verify actual video. The network client cannot simulate buttons or observe early boot. After normal Quit, verify both `exit 0` and `userdata RELEASED` and export again before power-off. The most recent snapshot stays in RAM for this check. If either field is missing, preserve the card and verify it with the read-only tool.

For optional live status, run `python -I -B scripts/device/sq_live.py watch "$pairing\SQ-LIVE.TXT" --seconds 300`. UDP updates are advisory and unauthenticated. A firewall can block them while SSH works. Do not open inbound internet ports to get these messages. Verify important results through SSH or physical readback.

## Measure a running core

Pair this boot and start the test game. Confirm the expected core on screen. From the repository root, choose a new local filename for each run.

```powershell
python -I -B scripts/device/measure_sq_session.py --core mgba --seconds 600 --interval 30 --output .\sq-mgba-run1.json
```

The PC requests only `status` while this command is running. Leave the game open until the command exits. Use an interval of 5 to 60 seconds and a duration from one interval to one hour. The final sample may take one extra interval to cover the requested duration on both clocks. No new SQ service or firmware change is needed.

The JSON file includes the boot, elapsed times, observed frequencies and memory readings where available. Check each metric's sample count before comparing medians. A missing reading has no value. A failed connection, unexpected core, recovery warning, save failure, missed sample or interrupted run leaves `complete` false. Review `reason` and preserve the reports before retrying with a new file.

### Check movement during a longer game

To reproduce the SQ 12 run, open **SQ Motion SNES** in Snes9x 2005 and verify the robot is at 14. Keep the game open and use a new output filename.

```powershell
python -IB scripts/device/measure_sq_session.py --core snes9x2005 --seconds 600 --interval 30 --check-session --output .\sq-motion-snes-01.json
```

In a separate shell, make short [BRIO movement traces](../controller/README.md#measure-movement-on-the-sq-motion-rail) near the beginning, middle and end. Use eight seconds per trace. Start and end each trace with the robot steady at 14. Hold Left for one second, allow a neutral pause at 0, then hold Right for one second. Keep the camera fixed. A trace records positions separately from the network measurements. Wait for the sampler to finish before closing the game.

Keep incomplete samples if the cable comes out. Repeat the full interval in a new file after reconnecting. Use the [report viewer](SQ-TEST.md#recover-reports-and-backups-on-windows) with `--video` on the eventual EXIT export to look for video thread counters. Older counters can rotate out of the log. A missing interval gives no evidence about dropped frames.

### Compare returns to the menu

Open one panel twice to warm up the core and save. Close Content and confirm the same idle menu on HDMI before each sample. Collect a baseline and one file after each subsequent reload and Close Content. Use the same boot, display mode and core throughout the series. Keep the first run separate from the comparison if the core created a save or loaded new assets.

```powershell
python -I -B scripts/device/measure_sq_session.py --core menu --seconds 10 --interval 5 --check-session --output .\sq-menu-00.json
```

Choose a fresh filename each time. `menu` requires an active RetroArch process with userdata mounted and no recognized core in the status response. Confirm the menu on HDMI. If memory keeps falling by several MiB per return, stop while the SQ still has room to quit normally and save the reports.

`--check-session` requests the report list before and after the timed samples. It saves only the START hash and any RESET and EXIT hashes. The check stops if the list is invalid, START is missing, FAULT is present or any of those three hashes appears, disappears or changes during sampling. READY, LATE and CART can arrive while the same game is running. This option also works with a running core. Use the same option for every window in a comparison.

Compare the baseline with each return in capture order. The [offline comparison](../scripts/device/compare_sq_menus.py) reads local JSON and requires no console connection.

```powershell
python -I -B scripts/device/compare_sq_menus.py .\sq-menu-00.json .\sq-menu-01.json .\sq-menu-02.json
```

The table reports medians in KiB. A negative change in available memory means the later menu had less. The last section compares the first and last windows using only counters present in every sample. Add `--json` for the per-window values. Compare legacy single status snapshots, timed measurements and timed measurements with report hashes in separate series. The tool rejects running games, mixed boots, different session hashes, incomplete measurements and overlapping windows. When single snapshots include a `reports` list, the tool compares START, RESET and EXIT across all available lists and rejects a FAULT. Status-only samples between those lists have no independent session check. A physical RESET can leave the boot number unchanged. Always start a fresh series after RESET. Matching hashes cannot rule out an unreported restart or a change of HDMI mode.

The [SQ 12 comparison](SQ-HARDWARE.md#sq-12-menu-measurements) used four windows per panel. The largest observed drop was 694 KiB. Keep the measurements and their original run order for follow-up comparisons.

Samples establish which core was loaded at those moments. They cannot establish frame rate, visible motion, audio quality or events between reads. Use the camera and repeat a known input sequence as well. After closing content, confirm the save by reopening it.

## A Linux board as a USB bridge

The Radxa ZERO 3E has already controlled the SQ as a USB gamepad over its [USB-C 1 OTG port](https://docs.radxa.com/en/zero/zero3/hardware-design/hardware-interface). The next experiment could combine [CDC ECM and HID](https://docs.kernel.org/usb/gadget-testing.html) with [configfs](https://docs.kernel.org/usb/gadget_configfs.html) on a board with a USB device controller. SQ 10 includes `cdc_ether`. Test both functions together before relying on them. Keep the [PoE and two-way 5 V isolation requirements](../controller/README.md#accessories). A private USB subnet would also need DHCP and a deliberate pairing and routing design. The current client expects the paired PC directly on the same subnet. Do not bridge the home LAN or enable an extra DHCP service there. This experiment cannot recover pre-kernel boot output.

## What the ports can do

The [physical console record](SQ-HARDWARE.md) and stock device tree identify an RK3128 running ARM Linux 4.4.159. The SQ 04 LATE report shows pad `1209:000c` at `1-1` on `10180000.usb`. The root hub reports 480 Mb/s and the pad negotiated 12 Mb/s. The CART report maps the reader to `101e0000.usb` at `3-1:1.1`. Its companion EHCI and OHCI controllers share a different PHY. The onboard GMAC is disabled in the device tree.

- **Front USB-A** is a USB 2.0 host. The [480 Mb/s figure](https://www.usb.org/sites/default/files/usb_20g.pdf#page=4) is a shared signalling rate. A gigabit adapter will run below gigabit speeds. Throughput on the console is unmeasured. HID controllers, keyboards and mice have kernel support. Controller mapping and simultaneous player support depend on the device, frontend and game. USB storage support is present but general automount stays disabled. The cartridge path remains separate. Wi-Fi, USB audio and USB serial drivers are outside this image.
- **Rear USB-C** is the [documented power input](https://www.hyperkinstore.com/blogs/resources/hyperkin-retron-sq-review-game-boy-720p-hd). In the [bench check](REMEDIATION.md#first-console-check) a PC saw no identifiable SQ data device. The dual-role controller is assigned to front host use and USB gadget startup is disabled. No usable rear host, PC link or Ethernet path has been demonstrated. A board schematic or physical trace check would be needed to establish whether any data pins are connected.

## Adapter coverage

The 13 modules include four helpers (`mii`, `libphy`, `microchip`, `usbnet`) and nine USB network drivers. These are candidates based on driver support. Physical revisions can differ under the same retail name or USB ID.

| Adapter family | Driver | Examples or caveats |
| --- | --- | --- |
| ASIX AX88178 | `asix` | `0b95:1780`, Plugable USB2-E1000 on this bench. Distinguish AX88178A below. |
| ASIX AX88772 series | `asix` | `0b95:7720`, `0b95:772b`. A useful first 10/100 option. |
| ASIX AX88179 / AX88178A | `ax88179_178a` | `0b95:1790` (StarTech USB31000S on this bench), `0b95:178a` |
| Realtek RTL8152 / RTL8153 | `r8152`, `cdc_ether` | `0bda:8152`, `0bda:8153`. The SDK native driver recognizes older chip versions 01–06. For `0bda:8153` already exposing standard ECM, the [small build-only change](../cfw/ethernet/rtl8153-ecm.patch) lets the class driver try first. Vendor-only newer revisions remain uncertain. |
| USB CDC ECM / NCM | `cdc_ether`, `cdc_ncm` | The emulated adapter used ECM. A generic USB hub without a network controller provides no Ethernet interface. |
| Microchip / SMSC | `smsc95xx`, `lan78xx` | Includes LAN9500, LAN7800 and LAN7850 IDs. |
| Davicom / CoreChip | `dm9601`, `sr9700` | Includes DM96xx and `0fe6:9700`. |

## Build and verification

Prepare the [full Docker SDK](../docker/README.md) and [ordinary Universal inputs](BUILD.md). The kernel tree at `HEAD:kernel` must match `4d34316e3f41f55dfa26674e262ba7c5aa3900c6`. For a native build also install Git, a host C compiler, make, bc, bison, flex, patch, tar, bzip2, libssl-dev, gcc-arm-linux-gnueabihf, binutils-arm-linux-gnueabihf and libc6-dev-armhf-cross. The tested SDK provides these tools.

Prepare [Dropbear](https://matt.ucc.asn.au/dropbear/dropbear.html) source once before building offline. The archive is a local build input. The [Buildroot digest](https://raw.githubusercontent.com/buildroot/buildroot/master/package/dropbear/dropbear.hash) and [OpenWrt recipe](https://raw.githubusercontent.com/openwrt/openwrt/main/package/network/services/dropbear/Makefile) agreed at preparation time. The wrapper and builder enforce the pin independently.

```powershell
$src = '.\buildroot\dl\dropbear-2026.95.tar.bz2'
[void][IO.Directory]::CreateDirectory((Join-Path $PWD 'buildroot\dl'))
if (-not (Test-Path -LiteralPath $src)) {
    curl.exe -fSL --output $src https://matt.ucc.asn.au/dropbear/releases/dropbear-2026.95.tar.bz2
    if ($LASTEXITCODE -ne 0) { throw 'Dropbear download failed' }
}
if ((Get-FileHash -LiteralPath $src -Algorithm SHA256).Hash -ine '931b8ed5e8f5493951af656bf0e52164e7cc49a073f8942fabb580472680ad36') {
    throw 'Dropbear source mismatch'
}
.\run_build.ps1 -Backend Docker -Edition Universal -FromSource -OutputDirectory .\release_output\sq-12-rebuild
```

Standard, Hardware and Universal now include Ethernet. Pass `-UsbEthernet:$false` or `--no-usb-ethernet` only for a comparison build. SQ 10 still compiles the reader loop module with the full SDK and pinned kernel sources in that configuration. The [bench builder](../scripts/build/sq_bench.py) links against the original ARM libc 2.26. It avoids a newer large-file dependency in the SDK. Neither development headers nor client keys enter the image.

The [builder](../scripts/build/sq_ethernet.py) takes a private Git snapshot of the pinned 4.4.159 tree. It uses the exact verified boot configuration and the 7,467 exports in the stock ARM Image. It checks module format, vermagic and imports in load order. It never force-loads modules. The shipped kernel, device tree, boot backup check and logo remain unchanged. The [service](../cfw/ethernet/S41ethernet.sh) supervises one eligible front adapter and the stock BusyBox DHCP client asynchronously. The [lease callback](../cfw/ethernet/lease.sh) keeps DNS in RAM and handles renewals. No lease details are needed on the card.

For a repeatable Linux test use `qemu-system-arm` with the [Orange Pi PC machine](https://www.qemu.org/docs/master/system/arm/orangepi.html), `dtc` and SquashFS tools. The test extracts the verified SQ zImage, modules and userspace into a temporary environment. Its test device tree translates the front USB node to a virtual OHCI hub. Never use this test device tree on the SQ.

```sh
img=release_output/sq-12/RetroN-SQ-Universal-12-Ethernet.img
python3 -IB tests/smoke_ethernet.py "$img"
# Optional paired diagnostics inside the guest, using loopback only
python3 -IB tests/smoke_ethernet.py "$img" --ssh
# Optional public DNS and TCP check
python3 -IB tests/smoke_ethernet.py "$img" --online
```

The unpaired test passed on the [December 15 SQ 12 build](REMEDIATION.md#sq-12-offline-results). Its paired guest reported `LAN READY` but failed before the client obtained the host record. On a subsequent test, look for `Verified the guest snapshot and save markers before pairing`. This confirms the local snapshot ran. The separate `Verified seven kernel memory counters` line requires a successful SSH status request.

To drive the actual SQ Check core, build the small ARM test host against the selected image. Use a fresh private Linux scratch directory for `$TEST_TMP`.

```sh
unsquashfs -processors 2 -o $((38912*512)) -d "$TEST_TMP/core" "$img" usr/lib/libretro/sqcheck_libretro.so
arm-linux-gnueabihf-gcc -std=c11 -O2 -Wall -Wextra -Werror -s tests/arm/sq_hold.c \
    -L"$TEST_TMP/core/usr/lib/libretro" -Wl,-rpath,/usr/lib/libretro \
    -l:sqcheck_libretro.so -o "$TEST_TMP/sq-hold"
python3 -IB tests/smoke_ethernet.py "$img" --online --hold-x "$TEST_TMP/sq-hold" --ssh
```

The earlier SQ 10 combined test passed with QEMU 10.2.1. It uses local OpenSSH utilities and a disposable client key for the virtual guest. The guest loaded all modules, kept a USB keyboard on the hub, acquired an address, reached its virtual gateway, removed the old network settings and reconnected after a virtual USB unplug. The online runs also passed the public DNS and TCP check. The controller test verified the 120-frame hold and sampled the green result in the rendered frame. This exercise uses the stock kernel with a virtual board and a small test init. It does not emulate the RK3128 DWC2 hardware or measure power, latency, game compatibility or throughput.

The SSH test matched the host code, verified fixed commands and report export, exercised the link test and confirmed clean release. It also checked the Select hold and display timeout. Without enrollment files the default image started no diagnostic listener. The [hardware record](SQ-HARDWARE.md#sq-07-with-the-plugable-adapter) describes the first physical Plugable run. See [SQ 10 validation](REMEDIATION.md#sq-10-validation).
