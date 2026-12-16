# Controller tests on the RetroN SQ

The standard wired SQ gamepad works without a PC. The optional `retro-controller-bridge` project supplies the PC-driven Makerdiary and Radxa devices. The `retro-joypad-receiver` project owns the Pico receiver and power kit. No sibling checkout is required. Run SQ commands here from the repository root.

The [version 1 input fixture](tests/arm/sq_input_v1.h) fixes the USB layout for the virtual joystick. The [SInput profile](../cfw/overlay/userdata/retroarch/autoconfig/Joypad_SInput.cfg) maps the Pico receiver. Pass an independently verified Joypad OS 2.4.0 UF2 with `--joypad-uf2` for the optional receiver test. The test reads a descriptor without executing the firmware.

## Accessories

- **Retro Controller Bridge** ships separately. Look in its `GUIDE.md` for the Radxa power isolation procedure and Makerdiary pairing and firmware steps. Both have controlled a physical SQ. The bridge's private test USB identity is for bench use.
- **Retro Joypad Receiver** contains the Pico W and Pico 2 W design and power kit. Look in its `receiver/VALIDATION.md` for the original SQ 02 virtual port results. Hardware pairing and multiplayer testing are pending.

The command tests exercise a simulated gamepad. Console settings and diagrams live here. Keep paired addresses, camera images, device exports and test logs outside source control.

## Checking the screen on Windows

Aim the Logitech BRIO at the display. Run the following in a separate terminal to see a single cropped still. Close the window and run again for a new frame.

```powershell
powershell.exe -NoProfile -File .\controller\Get-SQScreen.ps1
```

If the menu clips the selection cursor or the right-hand score, append `-WideMenu`. This uses a larger monitor crop for the 16:9 camera feed. It leaves 4:3 capture unchanged. Read the frontend version under **Information → System Information**.

If the left edge is still clipped, try `-WideMenu -LeftMarginPercent 7`. The extra margin accepts 0 to 8 percent of the camera width, keeps the right edge fixed and defaults to zero. Leave it at zero for the original SQ 10 movement measurements. Confirm **all 16 characters** on the physical display or in a fresh still before pairing. Avoid saving or sharing that screen.

For an in-memory viewer add `-AsBase64` to return the JPEG as text. The script uses Windows PowerShell 5.1 with shared, video-only access. It requires one Logitech BRIO identified by name and `046D:085E`. It never selects a different camera. The crop accounts for the BRIO's 4:3 and widescreen views at the tested bench position. Recheck its framing after moving the camera. The script saves no image or recording.

To time **SQ Unleashed**, leave the SQ off, select its HDMI input and run the following from the repository root. Turn on the SQ when the readiness prompt appears. The number sets the observation window in seconds.

```powershell
powershell.exe -NoProfile -File .\controller\Get-SQScreen.ps1 -MeasureSplashSeconds 60
```

The meter samples the center of the BRIO frame for the cyan and gold artwork. It returns only the span between the first and last matching samples, the count and the largest sample gap. Allow roughly one sample interval at each edge. Check framing and watch the screen as well. A different scene with similar colors can produce a false match. Missing transitions or a long gap during the logo prevent a timing result. Run `powershell.exe -NoProfile -File .\controller\tests\Test-SQSplash.ps1` for an offline test with the project artwork and diagnostic screen.

## Measure movement on the SQ Motion rail

This optional check uses the fixed SQ bench's Logitech BRIO at **1920 × 1080**. Use it with [the four Motion tests](../docs/SQ-TEST.md#test-from-the-controller). The position fit depends on the current camera angle, monitor, aspect ratio and bench crop. Select the system shown on screen. The tool cannot identify the program on its own. Check a still with `-WideMenu -LeftMarginPercent 7` first. If the mount has changed, recalibrate [the meter](MotionMeter.cs) before trusting positions.

With the robot at 0 or 14, run this from the repository root in Windows PowerShell 5.1. In a separate paired controller shell, hold the appropriate direction for one second and pause at each endpoint for about half a second. Alternate directions several times during capture. Pick a new filename for each trace.

```powershell
$trace = $null
$trace = .\controller\Get-SQScreen.ps1 -MeasureMotionSeconds 15 -MotionSystem SNES
if ($trace) {
    $dest = Join-Path ([Environment]::GetFolderPath("MyDocuments")) ("sq-snes-" + [guid]::NewGuid().ToString('N') + ".json")
    $trace | ConvertTo-Json -Compress | Out-File -FilePath $dest -NoClobber -Encoding utf8
    python -IB controller/review_motion.py $dest
    $dest
}
```

The interval can be 3 to 20 seconds. Choose GB, GBC, NES or SNES. The command samples a band of the screen and returns PC acquisition times and positions only. A value of −1 means unknown. The [offline review](review_motion.py) requires four consecutive samples near each endpoint. It measures ten steps from crossing 1.5 to crossing 11.5 in the direction of travel. It omits measurements with a reversal, a gap over 150 ms between valid positions or two step crossings in the same sample. These are quality checks for this bench. Add `--json` to see individual crossings.

Compare the rail readings with the [physical runs](../docs/SQ-HARDWARE.md#sq-12-motion-timing). The robot advances every four emulated frames. Camera acquisition, exposure and display scanout can shift the observed crossing times. This method cannot measure HDMI frame rate, input latency, small stutters or sound. The offline tests are `powershell.exe -NoProfile -File .\controller\tests\Test-SQMotion.ps1` and `python -IB controller/tests/test_motion.py`.

## ARM input test

Use an ordinary Linux account and a trusted [local image](../README.md) with its checksum. In addition to the [image test dependencies](../docs/BUILD.md), install `qemu-system-arm`, `cpio`, `gcc-arm-linux-gnueabihf` and `libc6-dev-armhf-cross`. Supply a generic ARMv7 kernel supporting QEMU's `virt` machine and its matching uncompressed `hid.ko`, `hid-generic.ko` and `uhid.ko`. The tested example used extracted Ubuntu armhf `linux-image-5.4.0-216-generic` and `linux-modules-5.4.0-216-generic` packages. Set `ARM_ROOT` to that extraction directory. No kernel or modules are installed on the host by this test.

```sh
version=5.4.0-216-generic
python3 -I -B controller/tests/smoke_input.py \
  release_output/sq-12/RetroN-SQ-Universal-12-Ethernet.img \
  --kernel "$ARM_ROOT/boot/vmlinuz-$version" \
  --modules "$ARM_ROOT/lib/modules/$version/kernel/drivers/hid"
```

The test verifies the image and extracts its filesystem into a temporary directory. The guest boots a test initramfs without a network adapter, disk or physical USB passthrough. The image's RetroArch and udev run with a fixed virtual joystick, headless output and a small purpose-written core. The core checks the 12 controls and Up+Right+A in order, including neutral between presses. Expect `SQ RESULT 13 presses 13 releases 0 errors` and a successful exit. This checks the input mapping under a generic Linux kernel. It cannot verify the RK3128 USB hardware, video, audio or gameplay.

