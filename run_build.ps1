<#
.SYNOPSIS
    Build and verify the RetroN SQ image. Existing releases are never replaced.
.DESCRIPTION
    Uses an existing Docker build image or Ubuntu WSL. The default build
    packages the verified stock runtime and CFW overlay offline.
    -FromSource compiles SQ 12 with the display buffer fix via Buildroot.
    Hardware and Universal repacks use the verified SQ 10 runtime.
    -SdkVolume selects a dedicated Docker named volume for that toolchain.
    -Edition Hardware or Universal selects the pinned local library and
    RetroArch 1.16 build. Only Universal can initialize blank ROMS on first boot.
    All editions include USB Ethernet by default. Pass -UsbEthernet:$false
    to make an explicit comparison image without the drivers or DHCP client.
#>
[CmdletBinding()]
param(
    [ValidateSet('Auto', 'Docker', 'WSL')][string]$Backend = 'Auto',
    [string]$OutputDirectory,
    [string]$StockRoot,
    [string]$CoresDirectory,
    [ValidateSet('Standard', 'Hardware', 'Universal')][string]$Edition = 'Standard',
    [switch]$UsbEthernet = $true,
    [switch]$FromSource,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{1,127}\z')]
    [string]$SdkVolume = 'retron_sq_build_cache',
    [switch]$CheckOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$hardware = $Edition -ne 'Standard'
$revision = if ($FromSource) { '12' } else { '11' }
$lanFlag = if ($UsbEthernet) { '--usb-ethernet' } else { '--no-usb-ethernet' }
if ($hardware -and $CoresDirectory) { throw 'Hardware editions select their own cores.' }
if (-not $OutputDirectory) {
    $OutputDirectory = Join-Path $PSScriptRoot 'release_output'
    if ($hardware) {
        $subdir = if ($FromSource) { "sq-$revision-rebuild" } else { "sq-$revision-repack" }
        $OutputDirectory = Join-Path $OutputDirectory $subdir
    }
    if ($UsbEthernet) { $OutputDirectory = Join-Path $OutputDirectory 'usb-ethernet' }
}
if (-not $StockRoot) { $StockRoot = $PSScriptRoot }

function ConvertTo-RetronLinuxPath([string]$Path) {
    $converted = & wsl.exe -d Ubuntu --exec /usr/bin/wslpath -a -u $Path
    if ($LASTEXITCODE -ne 0 -or -not $converted -or $converted -notmatch '^/') {
        throw "Cannot translate for Ubuntu WSL: $Path"
    }
    return $converted.Trim()
}

function Get-RetronMount([string]$Path, [string]$Destination, [bool]$ReadOnly = $true) {
    if ($Path.Contains(',')) { throw 'Docker bind mount paths cannot contain commas.' }
    $mount = "type=bind,source=$Path,target=$Destination"
    if ($ReadOnly) { $mount += ',readonly' }
    return $mount
}

function Test-RetronDockerImage([string]$Name) {
    if (-not (Get-Command docker.exe -ErrorAction SilentlyContinue)) { return $false }
    # Windows PowerShell 5.1 turns redirected native stderr into a terminating
    # error under Stop. A missing daemon or local image is a normal probe miss.
    $ErrorActionPreference = 'Continue'
    & docker.exe image inspect $Name *> $null
    return ($LASTEXITCODE -eq 0)
}

$tool = Join-Path $PSScriptRoot 'scripts\build\release_image.py'
if ($FromSource -and $CoresDirectory) { throw '-FromSource compiles its own cores.' }
if ($PSBoundParameters.ContainsKey('SdkVolume')) {
    if (-not $FromSource -or $Backend -eq 'WSL' -or $CheckOnly) {
        throw '-SdkVolume requires a Docker build with -FromSource.'
    }
    $Backend = 'Docker'
}
$stock = (Resolve-Path -LiteralPath $StockRoot).ProviderPath
& python -I -B $tool check-stock $stock
if ($LASTEXITCODE -ne 0) { throw 'Stock input verification failed.' }
$kernel = & git -C $PSScriptRoot rev-parse HEAD:kernel
if ($LASTEXITCODE -ne 0 -or $kernel -ne '4d34316e3f41f55dfa26674e262ba7c5aa3900c6') {
    throw 'Read-only cartridge access requires the verified SQ Linux 4.4.159 source tree.'
}
if ($UsbEthernet) {
    $server = Join-Path $PSScriptRoot 'buildroot/dl/dropbear-2026.95.tar.bz2'
    if (-not (Test-Path -LiteralPath $server -PathType Leaf) -or
        (Get-FileHash -LiteralPath $server -Algorithm SHA256).Hash -ine '931b8ed5e8f5493951af656bf0e52164e7cc49a073f8942fabb580472680ad36') {
        throw 'Missing or unverified Dropbear 2026.95 source. See docs/SQ-ETHERNET.md for offline build preparation.'
    }
}
if ($hardware) {
    $library = 'archive/known-good/retron-sq-cfw-v3.8.47-BOOTS.img'
    $runtime = 'release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img'
    $inputs = @($library)
    if (-not $FromSource) { $inputs += $runtime }
    foreach ($relative in $inputs) {
        if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot $relative) -PathType Leaf)) {
            if ($relative -eq $runtime) {
                throw 'Missing pinned SQ 10 runtime. Use -FromSource with a fresh output directory to compile the patched frontend.'
            }
            throw "Missing hardware build input $relative"
        }
    }
}
if ($CheckOnly) { return }

$release = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
$final = Join-Path $release 'retron_sq_cfw_v3.8.48_monolithic.img'
if ($hardware -or $UsbEthernet) {
    $flavor = switch ($Edition) {
        'Hardware' { 'Hardware' }
        'Universal' { 'Universal' }
        default { 'Standard' }
    }
    $final = Join-Path $release "RetroN-SQ-$flavor-$revision.img"
}
if ($UsbEthernet) { $final = $final -replace '\.img$', '-Ethernet.img' }
foreach ($path in $final, "$final.sha256", "$final.json") {
    if (Test-Path -LiteralPath $path) { throw "Use a fresh -OutputDirectory. Already exists: $path" }
}
if ($CoresDirectory) { $cores = (Resolve-Path -LiteralPath $CoresDirectory).ProviderPath }

$dockerImage = 'retron-sq-build'
if ($Backend -eq 'Auto') {
    # Even the offline edition builds the reader's loop module.
    $Backend = if (Test-RetronDockerImage $dockerImage) { 'Docker' } else { 'WSL' }
}
[void][IO.Directory]::CreateDirectory($release)
Write-Output "Building with $Backend in $release"
if ($Backend -eq 'Docker') {
    $options = @('run', '--rm', '--pull=never', '--mount', (Get-RetronMount $PSScriptRoot '/workspace'),
                 '--mount', (Get-RetronMount $release '/release' $false))
    $build = @('bash', '/workspace/scripts/build/build_release_image-v2.sh', '--release', '/release')
    $build += $lanFlag
    if ($hardware) {
        $build += @('--library-image', "/workspace/$library")
        if (-not $FromSource) { $build += @('--runtime-image', "/workspace/$runtime") }
        if ($Edition -eq 'Universal') { $build += '--universal' }
    }
    if ($stock -ne $PSScriptRoot) {
        $options += @('--mount', (Get-RetronMount $stock '/stock'))
        $build += @('--stock-root', '/stock')
    }
    if ($CoresDirectory) {
        $options += @('--mount', (Get-RetronMount $cores '/cores'))
        $build += @('--cores', '/cores')
    }
    if ($FromSource) {
        $options += @('--mount', "type=volume,source=$SdkVolume,target=/tmp/buildroot-build")
        $build += @('--from-source', '--out-of-tree', '/tmp/buildroot-build')
    } else {
        $options += @('--network', 'none')
    }
    & docker.exe @options $dockerImage @build
} else {
    $build = @((ConvertTo-RetronLinuxPath (Join-Path $PSScriptRoot 'scripts\build\build_release_image-v2.sh')),
               '--release', (ConvertTo-RetronLinuxPath $release), '--stock-root', (ConvertTo-RetronLinuxPath $stock))
    $build += $lanFlag
    if ($CoresDirectory) { $build += @('--cores', (ConvertTo-RetronLinuxPath $cores)) }
    if ($hardware) {
        $build += @('--library-image', (ConvertTo-RetronLinuxPath (Join-Path $PSScriptRoot $library)))
        if (-not $FromSource) {
            $build += @('--runtime-image', (ConvertTo-RetronLinuxPath (Join-Path $PSScriptRoot $runtime)))
        }
        if ($Edition -eq 'Universal') { $build += '--universal' }
    }
    if ($FromSource) { $build += '--from-source' }
    & wsl.exe -d Ubuntu --exec /bin/bash @build
}
if ($LASTEXITCODE -ne 0) { throw "$Backend build failed with exit code $LASTEXITCODE." }
& python -I -B $tool verify $final
if ($LASTEXITCODE -ne 0) { throw 'Host verification of the newly published image failed.' }
Write-Output "Verified build: $final"
