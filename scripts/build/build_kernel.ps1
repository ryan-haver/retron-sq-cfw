<#
.SYNOPSIS
    Check or build an experimental RK3128 kernel without changing kernel/ or release firmware.
.DESCRIPTION
    The Linux build uses a Git archive plus tracked working edits. Untracked
    kernel objects and .config files are excluded. Requires the full SDK Docker
    image or Ubuntu WSL with an ARM hard-float compiler. No device is accessed.
#>
[CmdletBinding()]
param(
    [ValidateSet('Docker','WSL')][string]$Backend = 'Docker',
    [string]$OutputDirectory,
    [ValidateRange(1,64)][int]$Jobs = 4,
    [string]$CrossCompile = 'arm-linux-gnueabihf-',
    [switch]$ConfigOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).ProviderPath
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $repo 'release_output\kernel-test' }
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if ($CrossCompile -cnotmatch '^[a-zA-Z0-9_./+-]+-$') { throw 'Expected a Linux compiler prefix ending in a dash.' }
$tree = & git -C $repo rev-parse HEAD:kernel
if ($LASTEXITCODE -ne 0 -or $tree -notmatch '^[a-f0-9]{40,64}$') { throw 'Missing tracked kernel source.' }
$edits = @(& git -C $repo -c core.quotepath=false -c core.safecrlf=false diff --name-only --no-renames HEAD -- kernel)
if ($LASTEXITCODE -ne 0) { throw 'Cannot determine tracked kernel changes.' }
foreach ($name in $edits) {
    if ($name -cnotmatch '^kernel/[^"\\]+$') { throw "Unsupported kernel path: $name" }
}
if (-not $ConfigOnly) {
    $image = Join-Path $out 'rk3128-brk01-experimental.img'
    if ((Test-Path -LiteralPath $image) -or (Test-Path -LiteralPath "$image.sha256")) {
        throw 'Choose a fresh kernel output directory.'
    }
    [void][IO.Directory]::CreateDirectory($out)
}
$build = @('--tree', $tree, '--jobs', "$Jobs", '--cross-compile', $CrossCompile)
if ($ConfigOnly) { $build += '--config-only' }
if ($edits.Count) { $build += '--changed'; $build += $edits }
Write-Output "Experimental build with $Backend using $($edits.Count) tracked working edits."
if ($Backend -eq 'Docker') {
    if ($repo.Contains(',') -or $out.Contains(',')) { throw 'Docker paths cannot contain commas.' }
    $options = @('run', '--rm', '--pull=never', '--network', 'none',
                 '--mount', "type=bind,source=$repo,target=/workspace,readonly")
    if (-not $ConfigOnly) { $options += @('--mount', "type=bind,source=$out,target=/kernel-release") }
    & docker.exe @options retron-sq-build python3 -B /workspace/scripts/build/build_kernel.py --release /kernel-release @build
} else {
    $script = & wsl.exe -d Ubuntu --exec /usr/bin/wslpath -a -u (Join-Path $PSScriptRoot 'build_kernel.py')
    if ($LASTEXITCODE -ne 0 -or $script -notmatch '^/') { throw 'Cannot locate the kernel runner in WSL.' }
    $destination = & wsl.exe -d Ubuntu --exec /usr/bin/wslpath -a -u $out
    if ($LASTEXITCODE -ne 0 -or $destination -notmatch '^/') { throw 'Cannot translate the output directory.' }
    & wsl.exe -d Ubuntu --exec python3 -B $script --release $destination @build
}
if ($LASTEXITCODE -ne 0) { throw "Kernel build failed with exit code $LASTEXITCODE." }
if (-not $ConfigOnly) {
    $sha = (Get-FileHash -Algorithm SHA256 -LiteralPath $image).Hash
    if ((Get-Content -Raw -LiteralPath "$image.sha256").TrimEnd() -ne "$sha  rk3128-brk01-experimental.img") {
        throw 'The published experimental image does not match its checksum.'
    }
    Write-Output "Verified experimental output $image. Stock release inputs were not changed."
}
