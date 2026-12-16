# RetroN SQ USB hubs, Bluetooth and external storage

Investigation on 14 December 2026. Target hardware is the Hyperkin RetroN SQ, RK3128, running the project's stock Linux 4.4.159 kernel. The primary image is **SQ 07 Universal Ethernet**. SQ 05 Ethernet is the comparison image.

[Powered Plugable](#powered-hub-from-the-amazon-link) · [Photo inventory](#ten-photographed-devices) · [Power and IDs](#power-and-usb-identity) · [Bluetooth](#bluetooth-controller-and-network-options) · [External libraries](#how-to-get-a-usable-external-library) · [Reproduce](#reproduce-the-checks) · [Bench checklist](#bench-order-and-handoff)

**Physical results** — The **UGREEN CM219** and **Makerdiary** worked together on SQ 08 with either the **Plugable USB2-E1000** or the **StarTech USB31000S**, one adapter at a time. Both cold boots passed the paired network test and all 12 controls. See the [console measurements](SQ-HARDWARE.md#sq-08-on-the-replacement-card). Use the **StarTech DKT30CSDHPD** as the first alternative dock on a suitable USB-C host. The **AUKEY CB-C65** is the simpler candidate for extra inputs and two card slots. The **Dockcase** display is useful at the bench, but the manufacturer excludes data-only hosts.

### Physical evidence from the SQ 07 bench session

On 14 December the console booted with the Makerdiary connected directly. The operator connected the hub later in the same boot. The SQ 07 bench agent reported all 12 controls working after RESET with SSH active. I checked the six exported boot records using [the report viewer](../scripts/device/review_sq_reports.py). Both RESET and EXIT show `TCP OK` with driver `asix`. The EXIT kernel log and device paths place the following devices together on the front controller.

| USB path | Device | ID and revision |
| --- | --- | --- |
| `1-1` | UGREEN USB 2 hub | `05e3:0610` rev `0663` |
| `1-1.3` | Makerdiary gamepad | `1209:000c` rev `0405` |
| `1-1.4` | Plugable USB2-E1000 | `0b95:1780` rev `0001` |

For local reproduction, use the private `ssh-quit` export in the [SQ 07 installation record](SQ-HARDWARE.md#sq-07-on-the-replacement-card). Keep the unredacted data private. The [earlier offline result](SQ-HARDWARE.md#sq-07-offline-run) predates hub attachment. The later internal cartridge reader issue is separate from the front USB observations. These records do not establish its cause.

**Still open** — Cold boot with the hub attached, auxiliary power state, upstream isolation, sustained load and other hub models. This run demonstrates a working combination with the existing hardware. It does not establish that buying a new powered hub is necessary. See the [PC inventory](SQ-HARDWARE.md#adapter-inventory) and [controller guide](../controller/README.md) for the device identification and bridge setup.

## Powered hub from the Amazon link

**Verdict for the [linked ASIN B075NMVGP7](https://www.amazon.com/dp/B075NMVGP7)** — A reasonable powered candidate for a receiver plus a NIC. [Plugable support links that ASIN directly to USB3-HUB7C](https://support.plugable.com/t/connect-3-usb-graphics-adapters-to-a-usb-hub/19236). Amazon's live seller page was inaccessible during research. Check the actual box for **USB3-HUB7C**, its 36 W adapter and the A-to-B data cable. This is separate from the photographed USB2-E1000 network adapter and the similarly named USB3-HUB7BC.

| What matters | Evidence and decision |
| --- | --- |
| Host and power | [Plugable specifications and box contents](https://plugable.com/products/usb3-hub7c) list USB 2.0 hosts, Linux 3.0+, a USB-A to USB-B host cable, and an external 12 V, 3 A adapter. Use that adapter only with the hub. Keep the SQ on its normal rear supply. |
| Peripheral ports | All seven are USB-A data ports. Ports 2–6 are rated at 5 V, 900 mA each and 1 and 7 also support BC 1.2 charging up to 1.5 A on compatible devices. Port ratings are maxima. Their sum exceeds the 36 W input. Neither charging nor the power brick overrides the SQ's USB 2.0 configuration checks. |
| Hub electronics | Plugable lists the [VIA VL817](https://www.via-labs.com/product_show.php?id=83). Its USB 2 side supports multiple transaction translators for mixed-speed devices. The chip has at most four downstream ports, so expect more than one internal hub stage on the seven-port product. Confirm actual port mapping and TT mode from the delivered revision. The SQ [hub](../kernel/drivers/usb/core/hub.c) and [DWC2 scheduler](../kernel/drivers/usb/dwc2/hcd_queue.c) have code for these transfers. The simulation below tests hub depth, with full-speed devices only. |
| Controls | [Plugable describes a latching power button](https://support.plugable.com/t/which-of-yalls-usb-hubs-require-a-button-press-to-enable-after-power-is-connected/24181). The LEDs indicate connections. [uhubctl](https://github.com/mvp/uhubctl#compatible-usb-hubs) reports software power switching only on the two charging ports of an older `2109:0813` variant. Treat selective receiver resets as an experiment requiring revision-specific verification. Leave the switch on during tests. |
| Open question | Plugable describes overcurrent protection. I found no explicit host-facing reverse-current guarantee for this revision. Ask support whether the AC-powered hub ever sources 5 V on the upstream USB-B VBUS pin when the host is off or disconnected, or have it checked on a qualified fixture. This is an unverified property, with no evidence here of a defect. The product FAQ mentions mixed reports on older Raspberry Pi setups. It does not test this SQ. |

**Trial wiring after the power check**

```text
normal SQ supply ──► SQ rear power
SQ front USB-A  ───► Plugable rear USB-B (supplied data cable)
hub 12 V supply ───► Plugable DC input
                     ├─ port 2   Makerdiary or wired controller
                     ├─ port 4   USB2-E1000 → private LAN
                     └─ port 6   later, one low-power reader
```

The port numbers give a repeatable starting layout. There is no documented speed advantage to these positions. Try a different port if needed and record the hub path. A low-power pad alone can be tested on the existing UGREEN. If the CM219's auxiliary input is verified to isolate upstream VBUS and the combined load passes the bench test, another hub may be unnecessary. The Plugable supplies power and ports. It has no built-in network adapter, Bluetooth receiver or USB-C downstream data port for the captive USB-C docks.

## Ten photographed devices

The photo column uses the time suffix from the owner's 14 December inventory. Keep the originals, hardware serials and network addresses private. A USB hub shares a host connection. A Bluetooth receiver needs a radio and software that converts controller reports into input the SQ accepts.

| Photo | Device | Useful job | Path to support |
| --- | --- | --- | --- |
| 14-22-08 | [UGREEN CM219, 25851](https://www.ugreen.com/en-au/products/au-25851) | Four USB-A ports for controller receivers, wired input, Ethernet or storage | **Physical SQ 07 hotplug pass** with the Makerdiary and USB2-E1000. Confirmed USB 2 and SuperSpeed hub functions on Windows. Check power before increasing the load. |
| 14-21-59 | [StarTech DKT30CSDHPD Rev B](https://www.startech.com/en-us/products/dkt30csdhpd) | Two USB-A ports, Gigabit Ethernet, SD | **Conditional.** StarTech lists USB 2.0 and 1.1 compatibility. Its fixed USB-C plug needs a proper downstream data port. The NIC has an extra driver caveat. |
| 14-22-02 | [AUKEY CB-C65](https://images.aukey.com/en/downloads/CB-C65%20User%20Manual.pdf) | Three USB-A ports plus SD and microSD, both cards usable together on supported hosts | **Conditional.** Bus-powered, fixed USB-C lead. Try the Radxa's host port. One receiver plus a separate ASIX NIC is possible within a verified power budget. No built-in network or radio. |
| 14-21-35 | [Dockcase DPR10P-EB Explorer](https://www.dockcase.com/products/dockcase-smart-10-in-1-usb-c-hub-hdmi-dp-explorer-edition) | Three USB-A ports, USB-C data, Ethernet, SD, microSD and a status display | **Experimental.** Detachable host cable, but [Dockcase excludes data-only ports](https://www.dockcase.com/cdn/shop/files/A__PC_07-2.png?v=1760170102). Test individual functions on a PC before considering SQ use. |
| 14-22-05 | [HTC VIVE Link Box 2PU6100](https://fcc.report/FCC-ID/NM82PU6100/2855460.pdf#page=7) | Bluetooth Classic and LE radio for an external Linux bridge | **Development candidate.** The SQ images lack a native Bluetooth stack. Try the Radxa first. The orange connectors serve a VIVE headset. |
| 14-21-42 | [USB2-E1000](https://plugable.com/products/usb2-e1000) | USB 2.0 Gigabit Ethernet | **Physical SQ 07 hotplug pass.** AX88178, `0b95:1780`, `asix`. TCP check and SSH diagnostics worked through the UGREEN. |
| 14-21-56 | [StarTech USB31000S](https://sgcdn.startech.com/005329/media/sets/USB31000S_Manual/USB31000S.pdf#page=8) | USB 3.0 Gigabit Ethernet with USB 2.0 fallback | **Tested on SQ 08.** AX88179, `0b95:1790`, `ax88179_178a`. The console acquired an address, completed a TCP check and exported reports. USB 2.0 power draw was not measured. |
| 14-21-49 | ASUS network dongle | Possible third wired NIC | **Unidentified.** The [ZenBook UX21E/UX31E variant](https://lkml.iu.edu/hypermail/linux/kernel/1111.2/01806.html) uses `0b95:7e2b`. That ID is in the [ASIX driver](../kernel/drivers/net/usb/asix_devices.c) and SQ 07 module. This is a lead only. Verify the plug, ID, revision and interfaces on this actual unit. |
| 14-21-46 | [Sabrent CR-CSDM](https://sabrent.com/products/cr-csdm) | Dual-slot UHS-II SD and microSD reader | **Useful now on a PC** for preparing spare cards and reading reports. Integrated USB-C cable. Direct SQ use needs a data-port path and external media support. |
| 14-21-52 | [Sabrent EC-SSHD](https://sabrent.com/products/ec-sshd) | USB to 2.5-inch SATA SSD or HDD | **Promising library device.** Vendor confirms USB 2.0 fallback. Check for bulk-only transport, adequate power and a separate read-only library mount. Exclude 3.5-inch drives. |

## How the ports constrain the design

The [SQ port and device-tree evidence](SQ-ETHERNET.md) puts the **front USB-A host** on `10180000.usb`. USB 2.0 high speed has a shared signalling ceiling of 480 Mb/s. A 1 Gb/s Ethernet link can negotiate at the RJ45 jack while actual throughput is much lower. All gamepads, readers and Ethernet share that host. The cartridge reader is on a different controller at `101e0000.usb`. Keep the rear USB-C on the usual SQ supply and the HDMI output on the display.

- **USB-C shape and USB protocol are separate questions.** A dock can support USB 2.0 while its host plug still needs a real USB-C downstream data port. The SQ rear jack has no demonstrated host data path. A spare hub's power-in jack cannot carry data.
- **Detachable host cable.** For a PC fallback test of the Dockcase, use a standards-compliant USB-A to USB-C data cable into its short-side host socket. Use a USB 2.0-only PC path, leave PD disconnected and first test the empty dock. This is outside the vendor's host list. Stop if unstable. The two USB 2.0 device sockets do not guarantee upstream fallback.
- **Fixed USB-C plugs.** Use the [Radxa ZERO 3E USB-C 2 host port](https://docs.radxa.com/en/zero/zero3/hardware-design/hardware-interface) for a first data-only test. An alternative on the SQ is a qualified powered hub with USB-A upstream and a real USB-C data port downstream. A stacked setup needs its own power and hotplug test. Avoid a passive USB-A male to USB-C female adapter. [USB-IF Type-C section 2.2](https://www.usb.org/sites/default/files/USB%20Type-C%20Spec%20R2.0%20-%20August%202019_0.pdf#page=32) excludes that adapter arrangement and [section 3.5.2](https://www.usb.org/sites/default/files/USB%20Type-C%20Spec%20R2.0%20-%20August%202019_0.pdf#page=78) specifies the A-to-C cable.
- **Video and charging.** The SQ USB-A path has no DisplayPort Alt Mode or USB-C PD negotiation. The travel docks' HDMI and DP connectors are outputs. They cannot capture the SQ screen. No hub in this set provides a PC-to-SQ USB host bridge. Never join the two hosts with a passive A-to-A lead.

## What the other hubs add

### StarTech travel dock

The [product table](https://www.startech.com/en-us/products/dkt30csdhpd) lists a VIA VL817S hub, Genesys Logic GL3224 reader and Realtek RTL8153B NIC. Treat these as model-level evidence until the photographed Rev B is enumerated. The [manual](https://sgcdn.startech.com/005329/media/sets/DKT30CSDHPD_Manual/USBC_Multiport_adapter_SD_card_reader_DKT30CSDHPD.pdf#page=5) distinguishes the attached host plug from the power-only USB-C receptacle and allows a host without PD. The listing and older manual quote different PD ratings. Neither establishes the draw in USB 2.0 mode.

The hub may support two controllers even if the network function fails. The pinned [r8152 driver](../kernel/drivers/net/usb/r8152.c) handles chip versions 01–06. [Upstream RTL8153B support](https://lists.openwall.net/linux-kernel/2016/06/28/620) added version 08. A USB product ID or `bcdDevice` revision alone cannot establish that internal version.

For `0bda:8153` check which configuration Linux selects. Both Ethernet images load `cdc_ether` before `r8152` and include the [ECM change](../cfw/ethernet/rtl8153-ecm.patch). A selected communications interface `02/06/00` gives ECM a chance. A vendor-only configuration with newer silicon may need a tested driver backport. If that fails, keep the dock's USB ports and use a separate ASIX dongle. The SQ service manages one network interface at a time.

### AUKEY and Dockcase

- The AUKEY has no PD pass-through or video dependency in its [manual](https://images.aukey.com/en/downloads/CB-C65%20User%20Manual.pdf). Its 5 V, 0.9 A total output rating assumes an adequate upstream source. The SQ's available current remains unknown. Start with an empty reader and one low-power input. If both slots work, a future picker needs to distinguish separate logical units and removal of just one card.
- The Dockcase has two USB 2.0 A sockets, one faster A socket and one C data socket. On a supported host its [D-Key and LCD](https://asset.conrad.com/media10/add/160267/c1/-/gl/003125121ML00/upute-za-rukovanje-3125121-dockcase-usb-c-prikljucna-stanica-pogodno-za-marku-universal-integrirani-zaslon-uklj-funkcija-punjenja-usb-c-po.pdf#page=6) can show connections, port speeds, Ethernet link rate, card information and dock sensors. Those readings cannot establish a DHCP lease, controller mapping, SQ temperature or upstream isolation. No documented custom SQ display interface was found. Neither the Ethernet chip nor a usable USB 2.0 host mode has been confirmed for this unit.

## Power and USB identity

A read-only Windows check used the standard hub connection and configuration descriptor queries used by [Microsoft USBView](https://github.com/microsoft/Windows-driver-samples/tree/main/usb/usbview). The [owner's hardware record](SQ-HARDWARE.md#adapter-inventory) identifies the physical hub. The two logical hub entries share a Windows container and upstream port. This is normal for a [USB 3 hub with a USB 2 companion](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/usb-faq--introductory-level). Only its USB 2 path can operate on the SQ.

| Observed device | Windows evidence | Implication |
| --- | --- | --- |
| UGREEN USB 2 side | `05e3:0610` rev `0663`, four ports, 480 Mb/s, class `09/00/01`, configuration `e0`, 100 mA | Hub with a single transaction translator. The reported power switching bits indicate grouped control. Do not plan independent port power cycling. |
| UGREEN SuperSpeed side | `05e3:0626` rev `0663`, four ports, class `09/00/03`, configuration `e0`, 0 mA | Same physical hub. Neither the separate entries nor their power fields imply extra ports or a measured power reserve. |
| USB2-E1000, port 4 | `0b95:1780` rev `0001`, high speed, 450 mA declared. Configuration 0 active. Windows [Code 28](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/cm-prob-failed-install). | Windows read the descriptor without configuring the NIC. Its missing Windows driver is independent of the SQ's Linux support. |
| StarTech USB31000S, port 3 | `0b95:1790` rev `0100`, SuperSpeed, 496 mA declared. Configuration 1 active. Windows driver present. | Good identification, including the photographed label. The observed SuperSpeed power number cannot be reused for USB 2.0. |
| Separate Realtek NIC | `0bda:8153` rev `31fd` on a different VIA hub path, Windows [Code 22](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/cm-prob-disabled). SuperSpeed, configuration 1 requests 184 mA, active value 0. | Disabled on this PC. No evidence ties it to the ASUS, Dockcase or StarTech travel dock. No driver settings were changed. |

**Power is the main unresolved hardware issue.** Configuration descriptors report a requested budget. No measurement of current, voltage, isolation or reverse current was made. The UGREEN reports self-power capability. That bit does not tell us whether its auxiliary supply is connected, whether it isolates the host, or the SQ front port's actual limit.

The pinned [USB hub code](../kernel/drivers/usb/core/hub.c) normally assigns **100 mA per child** when a USB 2 hub reports bus power and **500 mA** when it reports self-power. The [configuration selector](../kernel/drivers/usb/core/generic.c) rejects a device configuration that exceeds the assigned budget. The USB2-E1000's 450 mA request can therefore fail behind a hub reporting bus power. A hub reporting self-power can also overstate what is physically available. For the design limits see the [USB-IF hub load table](https://www.usb.org/sites/default/files/USB20_32_BC12_Drop_Droop_1_4_1.pdf#page=6).

1. Leave auxiliary inputs disconnected during first identification with one low-power pad. No high-draw disk, charging controller or NIC yet.
2. The CM219 label says 5 V, 2 A maximum. Its [auxiliary USB-C input](https://www.ugreenofficial.tr/ugreen-4-in-1-4xusb-a-usb-c-port-coklayici-hub-25851) supplies power only. Use an externally powered setup only after confirming [no upstream backfeed](https://usb.org/sites/default/files/USB-IFTestProc1_3.pdf#page=113) from reliable specifications or a qualified USB test fixture. Use a known isolated powered hub if this cannot be verified. A normal software inventory cannot perform this check.
3. Start with one NIC. Keep storage off the bus until the combination is stable. Do not add the SuperSpeed and USB 2 descriptor numbers to estimate an SQ load. Stop on repeated resets, disconnects, unexpected power, excessive heat or input loss.

## Bluetooth, controller and network options

The HTC is the only identified Bluetooth radio in the ten photos. Its [radio filing](https://fcc.report/FCC-ID/NM82PU6100/2855460.pdf#page=7) documents Bluetooth 4.1 dual mode. The Linux [VIVE driver change](https://github.com/torvalds/linux/commit/a57bac43468e005064d6560183b313b269403f0a) covers Broadcom `0bb4:0306`, vendor interface `ff/01/01`. The [firmware inventory](https://kernel.googlesource.com/pub/scm/linux/kernel/git/firmware/linux-firmware/%2B/a5539dc1c3c4c06eabdb815947b887674e9cf0cb/WHENCE) lists `brcm/BCM-0bb4-0306.hcd`. These are expected identifiers. The Link Box did not appear on the PC during this check. A hub ID such as [`0bb4:2744`](https://usb-ids.gowdy.us/read/UD/0bb4) alone cannot confirm an initialized radio.

```text
Bluetooth controller  →  VIVE Link Box  →  Radxa USB-C 2 (host)
                                          Radxa USB-C 1 (OTG gamepad)
                                                    ↓
                                      two-way 5 V isolation
                                                    ↓
                                      SQ front USB-A or qualified hub
```

- **Use existing bridges first.** The [Makerdiary and Radxa](../controller/README.md) each represented one USB pad on the physical SQ. The Makerdiary takes the project's bonded BLE commands from the PC. A general Bluetooth gamepad needs a receiver that implements its protocol. The [Pico W Joypad trial](../controller/README.md#accessories) is the direct-pairing option. [Earlier virtual tests](../controller/README.md#accessories) exercised four simultaneous joystick profiles and two emulated player ports. Those used another kernel. Physical multiplayer still depends on power, pairing, player assignment, core and game.
- **Prototype the HTC on Linux.** Use [HTC's original power supply and PC-facing USB cable](https://www.vive.com/eu/support/vive/category_howto/connecting-the-headset-to-your-computer.html). The photographed rating is 12 V DC, 1.5 A. Keep that power separate from the SQ and Radxa. Do not repurpose the orange headset power output. Verify the specific USB ID with `lsusb`, the driver with `lsusb -t` and the corresponding adapter with `bluetoothctl list`. Confirm an actual controller's press, hold, release and reconnect on Linux before implementing the relay.
- **Software still needed.** Extend [the Radxa bridge](../controller/README.md#accessories) to translate continuous controller state, handle neutral on disconnect, map buttons and test latency. Preserve the [PoE and USB isolation procedure](../controller/README.md#accessories). Controller remapping, accessible layouts, repeatable game tests and multiple independent pads can follow. A composite HID plus CDC ECM device is a separate [network bridge experiment](SQ-ETHERNET.md#a-linux-board-as-a-usb-bridge).
- **Native SQ Bluetooth** would need a suitable Bluetooth stack, driver match, firmware loader path, pairing and persistent device management, plus an input path into RetroArch. The pinned `btusb` source lacks the HTC vendor match. The kernel lacks BT, UHID and uinput. A custom userspace route via the packaged libusb would still need HCI handling, controller support and frontend integration. The [BTstack libusb port](https://github.com/bluekitchen/btstack/tree/master/port/libusb) is a research lead only. Audio would additionally require Bluetooth audio profiles, audio routing and latency tests.
- **Networking is independent.** SQ 07 can acquire a DHCP lease and run the deliberate link check. An [opt-in bench card](SQ-ETHERNET.md#pair-one-diagnostic-card) adds status, input and test progress summaries and report export via [restricted diagnostic commands](../cfw/ethernet/bench-query.sh). Live status is informational. These features do not turn a NIC into a gamepad, unrestricted shell or writable file share. Keep the old kernel on a trusted private LAN. Use the existing controller bridges for button control.

## Firmware support and missing pieces

I checked the boot image with [sq_boot.py](../scripts/device/sq_boot.py), matched [the release verifier](../scripts/build/release_image.py) against the image records, and inspected the actual root filesystems. The reference image used kernel source tree `21a8c49d7fbb8348b2865f7bcfc1be7968dc0234`. See the [build guide](BUILD.md#check-out-the-source) for the source tag's tree ID. The embedded configuration SHA-256 is `920c3f787e57bf1449b59d7f595973e1ba1d15088aa9855d61f5a2f4cb654bd3`. In the extracted device tree `usb@10180000` uses DWC2 with `dr_mode = "host"`. The internal reader controller `usb@101e0000` uses OHCI.

| Image checked | Whole disk image SHA-256 | Scope |
| --- | --- | --- |
| SQ Universal 07 Ethernet | `6929da37b375600d4bae6ae5aa53493f0565cfa9fcd2228dc70703a37cf22bfc` | Boot, module inventory, service, storage policy and mixed-device test |
| SQ Universal 05 Ethernet | `75a1c0e5b34f46600d70a04a5529fdf0de0129ac44c5adb6f219c9228e6fec90` | Comparison with the earlier Ethernet service |
| Standard Ethernet v3.8.48 | `25b1b4aa3a1cefe26401412e937df5c7f88c9a02a26e2758a51b9127eb3ee792` | Boot and packaged files only |

For each of the three images I checked all 13 module SHA-256 values against its own manifest and compared the packaged load order. The module sets are separately built. The key aliases for the two ASIX adapters and Realtek 8153 are present. Older **plain SQ 05 and 06** copies lack the Ethernet payload. Verify the exact image when interpreting a result.

| Function | What the build supports | Limit or next step |
| --- | --- | --- |
| Controller, keyboard and mouse | Built in with `USB_HID`, `HID_GENERIC`, `INPUT_EVDEV`, `INPUT_JOYDEV` and `JOYSTICK_XPAD` | Map the device in RetroArch, check all controls, hotplug and player assignment. HIDRAW, UHID and uinput are off. A working keyboard or mouse event by itself establishes no gamepad mapping. |
| USB network | The base config has `USB_NET_DRIVERS` off. The Ethernet releases add [verified modules](../scripts/build/sq_ethernet.py) for a subset of wired adapters. | A driver alias predicts binding eligibility. Link, DHCP, traffic, stability and latency are separate tests. Wireless and WLAN are off. |
| USB storage | `USB_STORAGE`, `BLK_DEV_SD` and `VFAT_FS` are built in. The kernel has ext4 with ext2 compatibility. | Look for USB mass-storage bulk-only transport (usually `08/06/50`). `USB_UAS` is off. Check USB 2.0 fallback even when the PC uses UAS. Use FAT32 first. NTFS is off and no ready exFAT path was verified. |
| Audio, cameras, serial devices | No `SND_USB_AUDIO`, `MEDIA_USB_SUPPORT`, `USB_SERIAL` or `USB_ACM` in the packaged configuration | A spare port alone cannot add these features. Keep camera or capture equipment on the PC. The LCD on a dock cannot replace video capture. |
| USB device mode | The kernel includes dual-role code, gadget support and ConfigFS mass storage. The active front port is a host. | ConfigFS HID and ECM are off, and the SQ's `S50usbdevice` startup path is disabled. An external bridge can present a USB peripheral to this host. |

### How to get a usable external library

The [stock-derived media checks](../cfw/overlay/etc/retron-storage.sh) reserve `mmcblk0p5` for writable `/userdata` and `mmcblk0p6` for read-only `/mnt/sdcard`. The only cartridge mount, `/media/usb0`, requires the internal path `101e0000.usb/usb3/3-1/3-1:1.1/`. The image's `usbmount.rules` does not mount arbitrary front media. A block device can enumerate successfully and still stay out of the menu. This applies to the Sabrent products and every dock reader.

**Least invasive new feature** — Build a separate, opt-in, read-only FAT32 library. The test below proves the kernel, RetroArch and both GBA cores can operate with the content and save files on different volumes. It does not enable automatic mounting in the released image.

1. Identify each candidate by its live front-controller ancestry, USB interface, logical unit (LUN), partition and device numbers. Reject the internal reader, system card, unexpected devices, duplicate mounts and ambiguous layouts. Never choose the first `sdX`. The internal reader has appeared more than two minutes after boot on hardware.
2. Reuse the block and mount checks for a **new** destination such as `/mnt/usb-library`. Require read-only `nodev,nosuid,noexec` mounting, an opt-in marker and a single unambiguous selection. Leave the cartridge rules, system setup and existing saves intact. Load game content only from intended directories. Keep cores, launch scripts and configuration on trusted system storage.
3. Keep saves and states in verified `/userdata`. Handle equal basenames on different cards by identifying the game content and preserving the current shared mGBA/gpSP save policy. Test on spare media. Include removal of one of two slots, clean eject, missing media on History launch and delayed cartridge appearance. Avoid pulling a drive during gameplay.
4. A later PC-side import or backup utility can use the Sabrent reader or SSD without changing SQ storage logic. Existing [report recovery](SQ-TEST.md#recover-reports-and-backups-on-windows) stays the first option. Network save synchronization would be a separate feature needing ownership, conflict handling and rollback.

## Reproduce the checks

### Windows identification without changing drivers

The [Windows helper](../scripts/device/sq_usb.py) uses the read-only queries in [USBView](https://github.com/microsoft/Windows-driver-samples/tree/main/usb/usbview), including [connection speed](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/usbioctl/ns-usbioctl-_usb_node_connection_information_ex) and [configuration descriptors](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/usbioctl/ni-usbioctl-ioctl_usb_get_descriptor_from_node_connection). It prints numeric fields, keeps the comparison in memory and writes no inventory files. Run one of the following at the project root. Use an empty reader and no attached drives to start.

```powershell
# For an unknown adapter or dock, start with it disconnected.
python -IB scripts\device\sq_usb.py --new

# Filter connected hardware by known or proposed IDs.
python -IB scripts\device\sq_usb.py 05e3:0610 05e3:0626 0b95:1780 0b95:1790
python -IB scripts\device\sq_usb.py 0b95:7e2b 0bda:8152 0bda:8153 0bb4:0306

# Four offline parser and comparison tests, no device required.
python -IB tests\test_sq_usb.py -v
```

- For `--new`, follow the two prompts, attaching only the target between them. Other concurrent USB changes can appear. If an identical device replaces one on the same port between samples it may be missed. A zero exit code means at least one matching device and no reported query failures. A partial result or no match returns 1. The tool limits output to eight configurations per device and 24 interface entries per configuration.
- Compare a normal host and a genuine USB 2.0 path separately. For captive USB-C plugs use a standards-compliant USB-C downstream port. Record parent hub, port, ID, revision, speed, `active` and each configuration's request. `active=0` means unconfigured. Interface values are number, alternate setting, class/subclass/protocol. A listed interface may be inactive. The USB 2 power unit is 2 mA, SuperSpeed uses 8 mA. The tool reports unknown when necessary.
- Windows tests found the two ASIX devices on the UGREEN during the original descriptor check. A later check of the packaged helper read VIA hub interfaces on both speed paths and returned no new devices for an unchanged comparison. The separate disabled Realtek exposed one `ff/ff/00` interface and an unreadable second configuration. Do not infer ECM presence or absence from that partial result. The helper performs no port switching, driver installation, current measurement or back-voltage test.

### Mixed-device test on Linux or WSL

The [Python runner](../tests/smoke_usb_hub.py) reuses [the Ethernet test](../tests/smoke_ethernet.py) to verify the release and extract a minimal guest. The [test init](../tests/arm/sq_usb_hub.sh) runs only as PID 1 in that guest. Never flash the [test device tree](../tests/arm/sq_ethernet.dts) or use the guest init on the console. No physical disk or host USB device is passed through.

Tested with Python 3.14.4, QEMU ARM 10.2.1, dtc 1.7.2, squashfs-tools 4.7.5, dosfstools 4.2 and mtools 4.0.49. Use the release's matching checksum, manifest and adjacent `Roms` folder. Run at the repository root. Set `TMPDIR` to the task's own writable scratch directory before running. Allow about 115 MiB of transient files per run. The temporary directory is cleaned on exit.

```bash
sq07=release_output/sq-07/RetroN-SQ-Universal-07-Ethernet.img
sq05=release_output/sq-05-ethernet/RetroN-SQ-Universal-05-Ethernet.img
python3 -IB tests/smoke_usb_hub.py "$sq07"
python3 -IB tests/smoke_usb_hub.py "$sq07" --local-only
python3 -IB tests/smoke_usb_hub.py "$sq07" --nested
python3 -IB tests/smoke_usb_hub.py "$sq07" --nested --local-only
python3 -IB tests/smoke_usb_hub.py "$sq05"
python3 -IB tests/smoke_usb_hub.py "$sq05" --local-only
python3 -IB tests/smoke_usb_hub.py "$sq05" --nested
python3 -IB tests/smoke_usb_hub.py "$sq05" --nested --local-only
```

| Image | Hub stages | Expected network state before removal and after reconnect | 14 Dec result |
| --- | --- | --- | --- |
| 07 Ethernet | 1 | LAN READY | Pass |
| 07 Ethernet | 1 | NO ROUTE | Pass |
| 07 Ethernet | 2 | LAN READY | Pass |
| 07 Ethernet | 2 | NO ROUTE | Pass |
| 05 Ethernet | 1 | LAN READY | Pass |
| 05 Ethernet | 1 | NO ROUTE | Pass |
| 05 Ethernet | 2 | LAN READY | Pass |
| 05 Ethernet | 2 | NO ROUTE | Pass |

**What a pass means**

1. The stock zImage boots with the packaged Ethernet service on QEMU's Orange Pi PC machine. A separate EHCI disk supplies a minimal read-only root. The front port is represented by OHCI with one or two four-port hubs. A keyboard, mouse, USB CDC ECM NIC (`0525:a4a2`) and USB bulk-only reader occupy the four ports of the last hub.
2. The reader presents **two independent 40 MiB FAT32 logical units** with distinct markers. The original SQ cartridge policy rejects both. The test mounts each read-only in a separate temporary location. Both contain the same original 4,096-byte [SQ Path](../cfw/hardware/sq_path.c) build. Its SHA-256 is `5e9d08e37b1bb9891703f873d087dfdd2827b1041c45f616803522c14cb6d093`.
3. mGBA runs the game from slot 0 while the NIC has a lease. Remove the virtual NIC, verify route cleanup, then run gpSP from slot 1. Reinsert the NIC, reacquire a lease, and run mGBA from slot 0 again. Each launch starts with a fresh save directory on guest RAM and receives Right on the virtual USB keyboard. In all 24 launches across the eight final runs the first six `.srm` bytes became `53 51 50 01 01 fe`, the game marker, version, score 01 and complement. The no-input pilot produced score 00. gpSP uses the [project core options](../cfw/overlay/userdata/retroarch/config/gpSP/gpSP.opt) for libretro saves with dynamic recompilation disabled. Without that setting a pilot created a different save extension.
4. Fresh Linux input events verify A down, A up and relative mouse motion after each launch and again after unmounting and removing the whole reader. The NIC retains its lease after that removal. `--local-only` provides DHCP without a gateway, so `NO ROUTE` is the expected success state. No public connection is requested. The service stops and clears routes. The last line must be `HUB-PASS`.

**Limits** — The hubs and their children ran at 12 Mb/s. This tests the packaged software against virtual hardware with a custom headless RetroArch configuration. There is no measurement of the SQ's port power, DWC2 timing, high-speed split transactions, real adapter drivers, a physical gamepad, pairing, display, sound or throughput. Saves lived in guest RAM only. A physical cold boot and a real save reload are separate checks.

## Bench order and handoff

1. **Baseline.** Use [SQ 07 on a spare card](SQ-TEST.md). The [SQ 07 offline record](SQ-HARDWARE.md#sq-07-offline-run) reports all 12 controls with a directly connected Makerdiary, `NO ADAPTER` and later `CART LOADER`. Start cartless for the hub test. Verify a pad directly, then through the empty hub. Use a separate cold boot to test the cartridge. Keep power sources separate as described above.
2. **One network adapter.** After the power check, add only the USB2-E1000 and a cable to a private DHCP router. Open SQ Hardware Check. Verify all 12 inputs, a saved marker, a game launch and normal Quit. Record the selected driver, link and lease status. Repeat with the USB31000S in the same port. For the StarTech dock, begin with the integrated NIC alone and record its USB configuration. On a data-only host, test individual functions even if the display outputs stay dark.
3. **Distinguish failures.** A missing hub points to the lead, host role, power or USB enumeration. A hub ID without a child calls for checking the port, power budget and USB 2 fallback. A NIC ID without a driver calls for checking the exact release, interface and driver. `NO LINK` points to carrier. `DHCP WAIT` points to the address service. `NO ROUTE` can be correct on an isolated network. `LAN READY` shows a configured address, route and DNS. Holding X alone for two seconds requests the [optional external test](SQ-ETHERNET.md#try-the-image). It is unnecessary for local control.
4. **Recovery.** Unplug only the RJ45 cable, then reconnect. Separately remove and reinsert one external NIC with the pad left attached. Verify no stuck buttons or pad reassignment, fresh lease, no repeated resets and normal cold boot. Add each extra receiver separately. Check simultaneous input and latency before attempting a reader or SSD. If using a wireless receiver with a noisy host, try a short USB extension for physical separation.
5. **Collect evidence.** Allow at least 30 seconds for LATE. For the internal reader allow at least five minutes and wait for copying to finish. Follow [clean Quit and report collection](SQ-TEST.md#recover-reports-and-backups-on-windows). Review the private export with [review_sq_reports.py](../scripts/device/review_sq_reports.py). Share only the redacted observations needed for the bench record. On a card already enrolled for diagnostics, the [restricted report export](SQ-ETHERNET.md#pair-one-diagnostic-card) is also available while the network works.

Record one line per combination in [the hardware record](SQ-HARDWARE.md). Keep names, device serials, MAC addresses, IPs, keys, boot logs and images out of shared test notes.

```text
date UTC | image + SHA prefix | hub/model + USB IDs/revision | power source + upstream test
port map + speed | pad 12/12 | NIC VID:PID + selected driver | link/DHCP state
reader slots + filesystem | game/core + reload | unplug/replug | cold boot | pass/fail + next check
```

**Support decision** — Label each function separately. Mark a specific physical combination supported only after a repeatable cold boot, working input and the relevant functional and recovery checks. Keep failures tied to the exact image and hardware revision. An unbound Ethernet function can coexist with useful controller ports on the same dock.
