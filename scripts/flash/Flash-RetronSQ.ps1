<#
.SYNOPSIS
    Verify a RetroN SQ build or interactively install it on one removable SD card.
.DESCRIPTION
    -ValidateOnly and -WhatIf never enumerate disks or require elevation.
    A real install erases the selected disk after a disk-specific confirmation.
    A matching .img.sha256 or a separately trusted -ExpectedSha256 is required.
    -ProvisionOnConsole preserves the Universal image's original compact layout.
    It clears future setup metadata and leaves expansion and FAT32 to the SQ.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$ImagePath,
    [ValidateRange(-1, 2147483647)][int]$DiskNumber = -1,
    [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
    [switch]$ValidateOnly,
    [switch]$ProvisionOnConsole
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $ImagePath) {
    $ImagePath = Join-Path $PSScriptRoot '..\..\release_output\usb-ethernet\RetroN-SQ-Standard-11-Ethernet.img'
}
. (Join-Path $PSScriptRoot 'FlashHelpers.ps1')
$tool = Join-Path $PSScriptRoot '..\build\release_image.py'
$formatter = Join-Path $PSScriptRoot 'fat32format.exe'
$file = Get-Item -LiteralPath $ImagePath -ErrorAction Stop
if ($file -isnot [IO.FileInfo] -or $file.Extension -ne '.img' -or
    ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw 'Select a regular, local whole-disk .img file.'
}
$verify = @('-I', '-B', $tool, 'verify', $file.FullName)
if ($ExpectedSha256) { $verify += @('--sha256', $ExpectedSha256) }
if ($ProvisionOnConsole) { $verify += '--require-universal' }

# Hold the source open without write/delete sharing until readback succeeds.
$image = [IO.File]::Open($file.FullName, 'Open', 'Read', 'Read')
try {
    $check = & python @verify
    if ($LASTEXITCODE -ne 0) { throw 'Image rejected. No disk selected.' }
    Write-Output "Verified $($file.FullName)"
    Write-Output $check
    if ($ValidateOnly -or $WhatIfPreference) { return }

    Assert-RetronAdministrator
    if ($DiskNumber -eq -1) {
        $choices = @(Get-Disk | Where-Object { $_.BusType -in 'SD', 'USB' -and
                    -not $_.IsBoot -and -not $_.IsSystem -and -not $_.IsReadOnly -and -not $_.IsOffline })
        if (-not $choices.Count) { throw 'No eligible reader found.' }
        $choices | Format-Table Number, FriendlyName, SerialNumber, Size, BusType | Out-Host
        $choice = Read-Host 'Enter the actual disk number of the backed-up SD card'
        if ($choice -notmatch '^[0-9]+$' -or [int]$choice -notin $choices.Number) {
            throw 'Invalid disk selection.'
        }
        $DiskNumber = [int]$choice
    }
    $target = Get-RetronTarget $DiskNumber
    $originalLayout = Get-RetronMediaLayout $target
    Assert-RetronSource $file.FullName $target
    Assert-RetronSource $PSCommandPath $target
    Assert-RetronSource (Get-Item -LiteralPath $tool).FullName $target
    if (-not $ExpectedSha256) { Assert-RetronSource "$($file.FullName).sha256" $target }
    if ($ProvisionOnConsole) { Assert-RetronSource "$($file.FullName).json" $target }
    $json = & python @verify --target-bytes $target.Size
    if ($LASTEXITCODE -ne 0) { throw 'Cannot prepare an exact target layout.' }
    $plan = $json | ConvertFrom-Json
    Assert-RetronPlan $plan $target.Size $image.Length
    if ((Get-RetronRegionHash $image 0 $image.Length) -ne $plan.sha256 -or
        (Get-RetronRegionHash $image (34 * 512) ($image.Length - 67 * 512)) -ne $plan.bodySha256) {
        throw 'Image or target changed after validation.'
    }
    $large = $plan.partitions[5].size -gt 32GB
    if ($ProvisionOnConsole) {
        $null = Get-RetronSetupEnd $plan
        Write-Warning 'Universal first boot will expand and format ROMS on the SQ. Do not format it in Windows.'
    } elseif ($large) {
        Assert-RetronFormatter $formatter
        Assert-RetronSource (Get-Item -LiteralPath $formatter).FullName $target
    }

    $target | Format-List Number, FriendlyName, SerialNumber, UniqueId, Size, BusType | Out-Host
    Write-Warning "All data on disk $DiskNumber will be lost. Disconnect other removable drives."
    if ((Read-Host "Type ERASE $DiskNumber to proceed") -cne "ERASE $DiskNumber") {
        Write-Output 'Cancelled before disk changes.'
        return
    }
    if (-not $PSCmdlet.ShouldProcess("disk $DiskNumber ($($target.FriendlyName))", 'Erase and install CFW')) {
        return
    }
    $current = Get-RetronTarget $DiskNumber $target
    if ((Get-RetronMediaLayout $current) -cne $originalLayout) {
        throw 'Card identity or partition layout changed. Aborting before erase.'
    }
    if ($current.PartitionStyle -ne 'RAW' -and $current.NumberOfPartitions -ne 0) {
        Clear-Disk -InputObject $current -RemoveData -RemoveOEM -Confirm:$false -ErrorAction Stop
        Update-Disk -Number $DiskNumber -ErrorAction Stop
        $current = Get-RetronTarget $DiskNumber $target
    }
    Assert-RetronEmptyDisk $current $target
    $emptyLayout = Get-RetronMediaLayout $current
    $current = Get-RetronTarget $DiskNumber $target
    if ((Get-RetronMediaLayout $current) -cne $emptyLayout) {
        throw 'Empty disk identity or partition layout changed before writing.'
    }
    $stream = Open-RetronDiskStream $current
    try {
        if ($current.PartitionStyle -eq 'MBR') {
            Assert-RetronEmptyMbr $stream $current.Signature
        }
        if ($ProvisionOnConsole) {
            Write-RetronCompact $image $stream $plan
        } else {
            Write-RetronLayout $image $stream $plan
        }
    } finally {
        $stream.Dispose()
    }
} finally {
    $image.Dispose()
}

if ($ProvisionOnConsole) {
    Write-Output 'Compact image and blank setup areas verified. Eject safely. Let the SQ prepare ROMS on first boot.'
    return
}

# Allow the reader to refresh. A stale/missing partition is never a format target.
for ($attempt = 0; $attempt -lt 10; $attempt++) {
    $current = Get-RetronTarget $DiskNumber $target
    Update-Disk -InputObject $current -ErrorAction Stop
    $current = Get-RetronTarget $DiskNumber $target
    if ($current.PartitionStyle -eq 'GPT' -and $current.NumberOfPartitions -eq 6) { break }
    Start-Sleep -Seconds 1
}
$roms = Get-RetronRomsPartition $target $plan
if ([string]$roms.DriveLetter -notmatch '^[A-Z]$') {
    $roms | Add-PartitionAccessPath -AssignDriveLetter -ErrorAction Stop
}
$letter = Get-RetronLetter $target $plan
if ($large) {
    Assert-RetronFormatter $formatter
    $letter = Get-RetronLetter $target $plan
    Invoke-RetronFat32Formatter $formatter $letter
    Update-Disk -Number $DiskNumber -ErrorAction Stop
    $volume = Get-RetronFatVolume $target $plan
    Set-Volume -InputObject $volume -NewFileSystemLabel 'ROMS' -ErrorAction Stop
} else {
    $roms = Get-RetronRomsPartition $target $plan
    Format-Volume -Partition $roms -FileSystem FAT32 -NewFileSystemLabel 'ROMS' -Confirm:$false -ErrorAction Stop | Out-Null
}

$volume = Get-RetronFatVolume $target $plan
$letter = Get-RetronLetter $target $plan
if ($volume.FileSystem -ne 'FAT32' -or $volume.FileSystemLabel -ne 'ROMS' -or $volume.DriveLetter -ne $letter) {
    throw 'ROMS volume verification failed.'
}
$folders = @('Cores', 'Shaders', 'Roms', 'Roms\Arcade', 'Roms\Atari - 2600',
    'Roms\Atari - 5200', 'Roms\Atari - 7800', 'Roms\Atari - Lynx', 'Roms\NEC - PC Engine',
    'Roms\NEC - TurboGrafx 16', 'Roms\Nintendo - Famicom Disk System', 'Roms\Nintendo - Game Boy',
    'Roms\Nintendo - Game Boy Advance', 'Roms\Nintendo - Game Boy Color', 'Roms\Nintendo - Nintendo 64',
    'Roms\Nintendo - Nintendo Entertainment System', 'Roms\Nintendo - Super Nintendo Entertainment System',
    'Roms\Nintendo - Virtual Boy', 'Roms\Sega - Game Gear', 'Roms\Sega - Genesis', 'Roms\Sega - Master System')
foreach ($folder in $folders) {
    Initialize-RetronFolder $letter $folder
}
Write-Output "Image readback and FAT32 verification passed. Copy games to $($letter):\Roms and eject safely."
