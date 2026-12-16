# Building SQ Unleashed

The [front page](../README.md) describes the **SQ 12 Universal + Ethernet** reference build. A local source checkout contains the project code and patches. You supply the matching stock components, offline library image, source packages and build environment. A release image and a complete personal card backup are different things. Keep both outside version control.

## Select a build

| Command options | Result |
| --- | --- |
| `-Edition Universal -FromSource` | SQ 12 with six cores, first-boot ROMS setup and the display-buffer fix |
| `-Edition Hardware -FromSource` | SQ 12 with the same emulator set and PC-managed ROMS setup |
| Hardware or Universal without `-FromSource` | SQ 11 repack using a separately verified SQ 10 runtime |
| Default Standard without `-FromSource` | SQ 11 with stock frontend and three cores |

Ethernet is on by default. The explicit comparison option `-UsbEthernet:$false` still requires the matching kernel sources for the read-only reader module.

## Check out the source

Use a Git checkout. A downloaded source ZIP has no Git tree objects for the module builder. From this repository root, check the kernel before staging local inputs.

```sh
git rev-parse HEAD:kernel
```

The required tree is `4d34316e3f41f55dfa26674e262ba7c5aa3900c6`. The builder reads this tree using Git, including on a Windows host. Preserve the hash check. [Buildroot](../docker/README.md#optional-buildroot-build) needs more files than the small Windows development view.

For the full source build, use a **fresh directory on a case-sensitive Linux filesystem** with no spaces in its path. Parts of the SDK contain filenames that collide on Windows. The module builder uses the tracked kernel tree directly, so you can keep it out of the checkout.

The source tag preserves the SDK's existing line endings and the relative link to `include/uapi/linux/input-event-codes.h`. The [SQ 12 reference build](SQ-USB-HUBS.md) used a different tree ID and reconstructed this same link during extraction. The reader and USB Ethernet driver sources are identical. The console tests cover the reference image. A full rebuild from this tag remains to be verified.

To build the published release candidate, clone the exact tag and keep the kernel out of the working directory. The SDK is large. Check the tree ID before preparing any inputs.

```sh
git clone --no-checkout --single-branch --branch v1.0.0-rc.1 \
  https://github.com/ryan-haver/retron-sq-cfw.git sq-build
cd sq-build
git sparse-checkout set --no-cone '/*' '!/kernel/'
git checkout --detach v1.0.0-rc.1
git rev-parse HEAD:kernel
```

For development from a local branch instead, set `SQ_SOURCE` to the absolute path of an existing Git checkout. This example uses only local Git objects and follows `main`.

```sh
git clone --no-checkout "$SQ_SOURCE" sq-build
cd sq-build
git sparse-checkout set --no-cone '/*' '!/kernel/'
git checkout main
git rev-parse HEAD:kernel
```

On the same Linux filesystem Git can share immutable objects using hard links. A local build clone points back to the source directory. The original Windows development view omits most unchanged vendor files to avoid a second full SDK checkout.

## Bring your own inputs

[release_image.py](../scripts/build/release_image.py) records the required stock sizes and digests. Under the stock root the six paths are

```text
rockdev/idbloader-original.img
firmware/uboot.img
firmware/trust.img
firmware/boot-stock.img
retron-sq-stock-extracted/partitions/rootfs.img
retron-sq-stock-extracted/partitions/userdata.img
```

If you have a matching stock image, extract into a fresh directory. The extractor checks each region first. Use PowerShell at the repository root on a prepared Windows build checkout.

```powershell
python -I -B scripts/build/release_image.py extract-stock C:\Backups\stock.img C:\RetroN\stock-inputs
python -I -B scripts/build/release_image.py check-stock C:\RetroN\stock-inputs
```

Hardware and Universal also require `archive/known-good/retron-sq-cfw-v3.8.47-BOOTS.img` under the project root for the offline databases. If you lack that verified library image, neither six-core edition can currently be reproduced from a stock dump alone. Repacking without `-FromSource` additionally needs `release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img`. Those private inputs stay outside Git.

Prepare the [pinned Dropbear archive and build tools](SQ-ETHERNET.md#build-and-verification). The Docker route needs the full [SDK image](../docker/README.md). Use a separate writable cache for a new checkout. The source build can fetch missing upstream packages. The normal packaging tools use an ordinary user, temporary Linux storage and `fakeroot` to preserve device metadata.

## Build SQ 12

The following commands use PowerShell, Python, Git and Docker. Use `-Backend WSL` for a prepared Ubuntu WSL environment. Replace the stock root if needed. Choose a new output folder on every run.

```powershell
$stock = 'C:\RetroN\stock-inputs'
$out = '.\release_output\sq-12-rebuild'
.\run_build.ps1 -StockRoot $stock -Edition Universal -FromSource -CheckOnly
.\run_build.ps1 -Backend Docker -StockRoot $stock -Edition Universal -FromSource -OutputDirectory $out
$image = Join-Path $out 'RetroN-SQ-Universal-12-Ethernet.img'
.\scripts\flash\Flash-RetronSQ.ps1 -ImagePath $image -ValidateOnly -ProvisionOnConsole
```

`-CheckOnly` inspects inputs. A full build also requires the SDK, sufficient disk space and all matching sources. The verification command stops before selecting any device.

For native Linux, set `STOCK_ROOT` to the verified input tree. The following example uses Bash and requires the same inputs, including a local library image.

```bash
bash scripts/build/build_release_image-v2.sh \
  --stock-root "$STOCK_ROOT" --from-source --universal --usb-ethernet \
  --library-image archive/known-good/retron-sq-cfw-v3.8.47-BOOTS.img \
  --out-of-tree "$HOME/sq12-buildroot" --release release_output/sq-12-rebuild
python3 -IB scripts/build/release_image.py verify \
  release_output/sq-12-rebuild/RetroN-SQ-Universal-12-Ethernet.img --require-universal
```

The builder compares the packed contents against staging, checks the filesystems and partition tables, and produces an image plus `.sha256` and `.json` sidecars. Keep the three together. Timestamps and filesystem metadata can change a fresh build's digest. The manifest describes the build-time checks. Physical results in [SQ-HARDWARE.md](SQ-HARDWARE.md) refer to a specific dated image.

## Test without a physical card

```sh
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s controller/tests -v
```

Some tests require Linux, cross-compilers or additional packages. Use the [offline test procedures](REMEDIATION.md#reproducing-the-checks) and distinguish missing prerequisites from passing tests. [Controller checks](../controller/README.md) use an in-repo USB fixture. The optional SInput check takes a verified UF2 as an explicit argument.

Run the first two PowerShell checks without any image or formatter. The installer simulations need a verified local image and a separately sourced [formatter](FLASHING-GUIDE.md). The tests verify the formatter hash without running it. For the optional file-backed check, reserve 320 MiB in a private temporary directory. The script refuses to replace an existing fixture.

```powershell
.\tests\test_build.ps1
.\tests\test_flash.ps1

# Use the verified $image from the build step.
$formatter = '.\scripts\flash\fat32format.exe'
.\tests\test_installer.ps1 -ImagePath $image -FormatterPath $formatter

# Optional layout file for inspection. Use a fresh name each time.
$fixture = Join-Path $env:TEMP ("sq-" + [guid]::NewGuid().ToString('N') + ".fixture")
.\tests\test_flash.ps1 -ImagePath $image -OutputFile $fixture -FormatterPath $formatter
```

For a real spare card, continue with [SD preparation](FLASHING-GUIDE.md). The external formatter is unnecessary for Universal's on-console setup.
