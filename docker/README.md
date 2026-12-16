# RetroN SQ build environment

Read the [SQ 12 build instructions](../docs/BUILD.md) first. The examples here explain the toolchain. A command without `-Edition Universal -FromSource` can produce a different edition or revision. Run Docker commands from the project root. Building this environment requires network access. The normal firmware build uses only verified local files. All editions now include USB Ethernet. Prepare the [pinned sources](../docs/SQ-ETHERNET.md) in the checkout and build the full SDK first.

```powershell
docker build -t retron-sq-build ./docker
.\run_build.ps1 -Backend Docker -OutputDirectory .\release_output\docker-test
```

Rebuild the image when the Dockerfile changes. The container runs as `builder`. The PowerShell wrapper mounts the project read-only, a separate writable output directory at `/release` and any explicit input folders read-only. It disables networking for the default firmware build. No privileged container, device passthrough or loop mount is needed.

On Linux use a new writable output directory. Make sure the container user can create files and hard links there.

```sh
mkdir release-docker
docker run --rm --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/release-docker,target=/release" \
  retron-sq-build bash scripts/build/build_release_image-v2.sh --release /release
```

See the [main build guide](../docs/BUILD.md) for input names, checksums, native Linux dependencies and WSL usage. The packaging stage runs under `fakeroot` to preserve the console device node. The complete image, SHA-256 file and build record go in the requested output folder.

## Optional Buildroot build

Build the full toolchain environment first. SQ 12 compiles a matching read-only reader module for every edition, including comparison builds with Ethernet disabled. The smaller `packaging` target omits the required compilers. Use the full SDK and the pinned kernel tree even when reusing an existing runtime.

```powershell
docker build -t retron-sq-build ./docker
.\run_build.ps1 -Backend Docker -FromSource -OutputDirectory .\release_output\sdk-test
```

The default build retains the matching stock ARM runtime. For development, `-FromSource` requests the legacy SDK frontend and its gpSP, Gambatte, FCEUmm and Snes9x 2005 targets. It enables network access for missing archives and mounts the named volume `retron_sq_build_cache` at `/tmp/buildroot-build`. Use this only with a dedicated writable volume and a trusted SDK. Old caches owned by root or built for different configurations can fail. Do not reuse a cache of uncertain origin.

To start fresh without deleting or changing an older cache, choose a new volume name and release directory. Specifying `-SdkVolume` selects Docker. Named volumes persist after the container exits.

```powershell
.\run_build.ps1 -FromSource -SdkVolume retron_sq_build_v2 -OutputDirectory .\release_output\sdk-v2
```

Use a separate cache when changing the checkout, toolchain, package configuration or patches. The builder accepts an empty directory or a matching RetroN SQ configuration. It takes an exclusive lock while compiling and copying the frontend and cores to private staging. A concurrent build targeting that volume stops. The checks cannot tell whether a previous build used different sources at the same path.

Allow room for source archives, intermediate objects, compiler cache and image staging. The clean Docker test used about 5 GiB of Linux build storage. Other hosts and cache contents can require more. Repacking a pinned runtime in the full SDK does not need the Buildroot cache.

On a Linux development host, keep the output outside the SDK tree on a case-sensitive filesystem. Use paths without spaces for Buildroot. The SDK needs a compiler toolchain, make, a Python command, bison, flex, m4, cpio, patch, rsync, unzip and other tools listed in [Dockerfile](Dockerfile).

```sh
bash scripts/build/build_release_image-v2.sh --from-source \
  --out-of-tree "$HOME/retron-sq-build" --release release-source
```

Buildroot uses the project’s `retron_sq_defconfig` and checks the actual generated configuration. It first looks for archived downloads in `buildroot/dl`. Downloads, compiler cache and generated packages are written under the specified Linux build directory. An omitted `--out-of-tree` uses temporary storage. Buildroot runs as an ordinary user. A compilation, dependency or ABI failure stops the build. No stale frontend or partial set of cores is published.

This mode keeps the same stock kernel, bootloader and userspace libraries. It does not rebuild or sign boot firmware. Check the [review record](../docs/REMEDIATION.md) for what has actually been verified.
