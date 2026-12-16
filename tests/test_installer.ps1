<#
.SYNOPSIS
    Run the installer on a verified local image and a simulated SD card.
.DESCRIPTION
    The production entry script is copied byte for byte. Its helpers are
    preloaded here, then the Windows device, folder and prompt operations are
    replaced with test doubles. No formatter executable is staged or launched.
#>
[Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSAvoidOverwritingBuiltInCmdlets', '', Scope='Function', Target='^(Read|Out)-Host$', Justification='Mock only the two console interactions within this isolated test script.')]
[CmdletBinding()]
param([string]$ImagePath, [string]$FormatterPath)
if ($MyInvocation.InvocationName -eq '.') {
    throw 'Run this script in its own scope so the simulated commands stay local.'
}
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$source = Join-Path $repo 'scripts\flash'
if (-not $ImagePath) {
    $ImagePath = Join-Path $repo 'release_output\usb-ethernet\RetroN-SQ-Standard-11-Ethernet.img'
}
$imageFile = (Get-Item -LiteralPath $ImagePath).FullName
. (Join-Path $source 'FlashHelpers.ps1')
$checkFormatter = (Get-Command Assert-RetronFormatter).ScriptBlock
$actualFormatter = if ($FormatterPath) { $FormatterPath } else { Join-Path $source 'fat32format.exe' }
& $checkFormatter $actualFormatter
if (-not ('RetronTests.SimulatedCard' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot 'SimulatedCard.cs')
}

function Assert-Condition([bool]$Ok, [string]$Message) {
    if (-not $Ok) { throw "Installer test invariant failed: $Message" }
}

function Assert-RetronAdministrator {
    $trial.CheckedAdmin = $true
    if ($trial.Fault -eq 'elevation') { throw 'Fixture requires elevation.' }
}

function Read-Host([string]$Prompt) {
    if ($Prompt -like 'Enter the actual disk number*') {
        if ($trial.Fault -eq 'selection') { return '8' }
        return '5'
    }
    Assert-Condition ($Prompt -ceq 'Type ERASE 5 to proceed') 'confirmation for another disk'
    if ($trial.Fault -eq 'cancel') { return 'ERASE 4' }
    if ($trial.Fault -eq 'swapped') { $trial.Media.UniqueId = 'different-card' }
    # A reader can keep the same path, serial, unique ID and capacity when
    # the actual media changes. Simulate that during the confirmation prompt.
    if ($trial.Fault -eq 'gpt-identity') { $trial.Media.Guid = [guid]::NewGuid().ToString('B') }
    if ($trial.Fault -eq 'mbr-identity') { $trial.Media.Signature++ }
    if ($trial.Fault -eq 'new-partition') { $trial.Existing.Guid = [guid]::NewGuid().ToString('B') }
    if ($trial.Fault -eq 'resized') { $trial.Existing.Size -= 512 }
    if ($trial.Fault -eq 'changed-style') { $trial.Media.PartitionStyle = 'MBR' }
    $trial.Confirmed = $true
    return 'ERASE 5'
}

function Out-Host {
    # Keep formatting records out of the test results.
    process { }
}

function Get-Disk {
    [CmdletBinding()]
    param([int]$Number)
    Assert-Condition $trial.CheckedAdmin 'accessed a disk before elevation check'
    Assert-Condition (-not $PSBoundParameters.ContainsKey('Number') -or $Number -eq 5) 'wrong disk requested'
    $trial.Queries++
    $trial.Media.PSObject.Copy()
}

function Get-RetronReader([int]$Number) {
    Assert-Condition ($Number -eq 5) 'wrong reader'
    $count = $trial.Media.NumberOfPartitions
    if ($trial.Fault -in 'gpt-disagrees','mbr-disagrees') { $count = 1 }
    if ($trial.Fault -in 'gpt-no-count','mbr-no-count') { $count = $null }
    if ($trial.Fault -eq 'mbr-switched' -and $trial.Confirmed -and $count -eq 0) {
        $trial.Media.Signature++
    }
    if ($trial.Fault -eq 'gpt-switched' -and $count -eq 0) {
        $trial.Media.Guid = [guid]::NewGuid().ToString('B')
    }
    [pscustomobject]@{ Index = 5; Capabilities = @(3, 7); Partitions = $count }
}

function Get-Partition {
    [CmdletBinding()]
    param($DiskNumber, $DriveLetter, $Volume)
    if ($Volume) {
        Assert-Condition ([bool]$Volume.Path) 'missing source mapping'
        $number = if ($trial.Fault -eq 'source') { 5 } else { 2 }
        return [pscustomobject]@{ DiskNumber = $number }
    }
    if ($DriveLetter) {
        Assert-Condition ($DriveLetter -eq 'R') 'unexpected letter'
        $mapped = $trial.Parts[5].PSObject.Copy()
        if ($trial.Fault -eq 'remap') { $mapped.DiskNumber = 7 }
        return $mapped
    }
    Assert-Condition ($DiskNumber -eq 5) 'enumerated another disk'
    if (-not $trial.Card) { return $trial.Existing.PSObject.Copy() }
    $trial.Parts
}

function Get-Volume {
    [CmdletBinding()]
    param($FilePath, $Partition)
    if ($FilePath) { return [pscustomobject]@{ Path = $FilePath } }
    Assert-Condition ($Partition.DiskNumber -eq 5 -and $Partition.PartitionNumber -eq 6) 'wrong FAT volume'
    Assert-Condition $trial.Formatted 'queried new volume before formatting'
    $trial.Volume.PSObject.Copy()
}

function Clear-Disk {
    [CmdletBinding(SupportsShouldProcess)]
    param($InputObject, [switch]$RemoveData, [switch]$RemoveOEM)
    Assert-Condition ($trial.Confirmed -and $InputObject.UniqueId -eq 'fixture-5') 'unconfirmed target'
    Assert-Condition ($RemoveData -and $RemoveOEM) 'incomplete clear command'
    Assert-Condition ($trial.Fault -notin 'gpt-identity','mbr-identity','new-partition','resized','changed-style') 'accepted different media after confirmation'
    if ($PSCmdlet.ShouldProcess('memory card', 'record clear')) {
        $trial.Events.Add('clear')
        if ($trial.Fault -eq 'clear') { throw 'Simulated clear failure.' }
        if ($trial.Fault -ne 'stale') {
            $trial.Media.PartitionStyle = 'RAW'
            $trial.Media.NumberOfPartitions = 0
            if ($trial.Fault -in 'gpt-after','gpt-disagrees','gpt-no-count','gpt-switched') {
                $trial.Media.PartitionStyle = 'GPT'
                $trial.Media.Guid = [guid]::NewGuid().ToString('B')
            }
            if ($trial.Fault -eq 'mbr-after') { $trial.Media.PartitionStyle = 'MBR' }
            if ($trial.Fault -eq 'mbr-reinitialized') {
                $trial.Media.PartitionStyle = 'MBR'
                $trial.Media.Signature = [uint32]1964834491
            }
        }
    }
}

function Open-RetronDiskStream($Disk) {
    Assert-Condition ($trial.Confirmed -and $Disk.Path -ceq 'fixture://card5') 'wrong stream'
    $style = if ($trial.Fault -in 'gpt-after','gpt-empty') { 'GPT' } else { 'RAW' }
    if ($trial.Fault -in 'mbr-reinitialized','mbr-empty' -or $trial.Fault -like 'mbr-sector-*') {
        $style = 'MBR'
    }
    Assert-Condition ($Disk.PartitionStyle -eq $style -and $Disk.NumberOfPartitions -eq 0) 'nonempty disk'
    $trial.Events.Add('open')
    $trial.Card = [RetronTests.SimulatedCard]::new($Disk.Size, $trial.Fault)
    if ($style -eq 'MBR') { $trial.Card.EmptyMbrSignature = $Disk.Signature }
    return $trial.Card
}

function Update-Disk {
    [CmdletBinding(SupportsShouldProcess)]
    param($Number, $InputObject)
    if (-not $PSCmdlet.ShouldProcess('memory card', 'refresh simulated disk')) { return }
    Assert-Condition ($Number -eq 5 -or $InputObject.Number -eq 5) 'wrong disk refresh'
    if (-not $trial.Card) { return }
    $card = $trial.Card
    Assert-Condition ($card.Flushed -and $card.Closed) 'refreshed before close'
    Assert-Condition ($card.Written -eq 286720000 -and $card.ReadBack -eq $card.Written) 'incomplete readback'
    if ($trial.Parts) { return }
    if ($trial.Fault -eq 'delayed' -and -not $trial.Waited) {
        $trial.Waited = $true
        return
    }
    if ($trial.Fault -eq 'replaced') { $trial.Media.SerialNumber = 'new-card' }
    $trial.Media.PartitionStyle = 'GPT'
    $trial.Media.NumberOfPartitions = 6
    # Generate simulated Storage objects from the GPT actually written, with
    # the same unsigned byte counts and single-character drive letter.
    $bytes = $card.Primary
    $trial.Parts = @(for ($n = 0; $n -lt 6; $n++) {
        $entry = 1024 + 128 * $n
        $first = [BitConverter]::ToUInt64($bytes, $entry + 32)
        $last = [BitConverter]::ToUInt64($bytes, $entry + 40)
        [pscustomobject]@{
            DiskNumber = [uint32]5; PartitionNumber = [uint32]($n + 1)
            Offset = [uint64]($first * 512); Size = [uint64](($last - $first + 1) * 512)
            GptType = [guid]::new([byte[]]$bytes[$entry..($entry+15)]).ToString('B')
            Guid = [guid]::new([byte[]]$bytes[($entry+16)..($entry+31)]).ToString('B')
            DriveLetter = [char]0; IsSystem = $false; IsBoot = $false
        }
    })
    Assert-Condition ($trial.Parts[5].Offset + $trial.Parts[5].Size -eq $card.Length - 33*512) 'wrong ROMS extent'
    if ($trial.Fault -eq 'partition') { $trial.Parts[5].Offset += 512 }
    if ($trial.Fault -eq 'assigned') { $trial.Parts[5].DriveLetter = [char]'R' }
}

function Add-PartitionAccessPath {
    [CmdletBinding(SupportsShouldProcess)]
    param([Parameter(ValueFromPipeline)]$InputObject, [switch]$AssignDriveLetter)
    process {
        Assert-Condition ($AssignDriveLetter -and $InputObject.DiskNumber -eq 5 -and
                          $InputObject.PartitionNumber -eq 6) 'letter assignment outside ROMS'
        if ($PSCmdlet.ShouldProcess('memory card', 'assign simulated letter')) {
            $trial.Events.Add('letter')
            if ($trial.Fault -ne 'no-letter') { $trial.Parts[5].DriveLetter = [char]'R' }
        }
    }
}

function Format-Volume {
    [CmdletBinding(SupportsShouldProcess)]
    param($Partition, $FileSystem, $NewFileSystemLabel)
    Assert-Condition ($Partition.DiskNumber -eq 5 -and $Partition.PartitionNumber -eq 6 -and
                      $Partition.Size -le 32GB -and $Partition.DriveLetter -eq 'R') 'wrong format target'
    Assert-Condition ($FileSystem -ceq 'FAT32' -and $NewFileSystemLabel -ceq 'ROMS') 'wrong format'
    if ($PSCmdlet.ShouldProcess('memory card', 'record Windows FAT32 format')) {
        $trial.Events.Add('native')
        if ($trial.Fault -eq 'format') { throw 'Simulated format error.' }
        $trial.Formatted = $true
        $trial.Volume.FileSystem = if ($trial.Fault -eq 'filesystem') { 'NTFS' } else { $FileSystem }
        $trial.Volume.FileSystemLabel = $NewFileSystemLabel
    }
}

function Assert-RetronFormatter([string]$Path) {
    Assert-Condition ($Path -ceq $placeholder) 'unexpected formatter path'
    $trial.FormatterChecks++
    if ($trial.Fault -eq 'formatter' -or ($trial.Fault -eq 'changed-tool' -and $trial.FormatterChecks -gt 1)) {
        throw 'Simulated formatter checksum mismatch.'
    }
    & $checkFormatter $actualFormatter
}

function Invoke-RetronFat32Formatter([string]$Path, [string]$Letter) {
    Assert-Condition ($Path -ceq $placeholder -and $Letter -eq 'R') 'wrong external formatter arguments'
    Assert-Condition ($trial.FormatterChecks -ge 2 -and $trial.Parts[5].Size -gt 32GB) 'unchecked formatter'
    $trial.Events.Add('large')
    if ($trial.Fault -eq 'large-format') { throw 'Simulated external format error.' }
    $trial.Formatted = $true
    $trial.Volume.FileSystem = 'FAT32'
}

function Set-Volume {
    [CmdletBinding(SupportsShouldProcess)]
    param($InputObject, $NewFileSystemLabel)
    Assert-Condition ($InputObject.DriveLetter -eq 'R' -and $InputObject.FileSystem -eq 'FAT32' -and
                      $NewFileSystemLabel -ceq 'ROMS') 'labelled wrong volume'
    if ($PSCmdlet.ShouldProcess('memory card', 'record label')) {
        $trial.Events.Add('label')
        if ($trial.Fault -ne 'label') { $trial.Volume.FileSystemLabel = $NewFileSystemLabel }
    }
}

function Initialize-RetronFolder([string]$Letter, [string]$Folder) {
    Assert-Condition ($Letter -eq 'R' -and $trial.Volume.FileSystemLabel -ceq 'ROMS') 'unverified volume'
    if (-not $trial.Folders.Count) { $trial.Events.Add('folders') }
    if ($trial.Fault -eq 'folders') { throw 'Simulated folder error.' }
    $trial.Folders.Add($Folder)
}

function Test-InstallCase([string]$Fault, [string]$Expected, [string]$ErrorText = '', [long]$Bytes = 4GB,
                          [switch]$Compact) {
    $trial = [pscustomobject]@{
        Fault = $Fault; CheckedAdmin = $false; Confirmed = $false; Waited = $false
        Card = $null; Parts = @(); Queries = 0; Formatted = $false; FormatterChecks = 0
        Events = [Collections.Generic.List[string]]::new()
        Folders = [Collections.Generic.List[string]]::new()
        Volume = [pscustomobject]@{ DriveLetter = [char]'R'; FileSystem = ''; FileSystemLabel = '' }
        Existing = [pscustomobject]@{
            DiskNumber = [uint32]5; PartitionNumber = [uint32]1; Offset = [uint64]1MB; Size = [uint64]2GB
            Guid = [guid]::NewGuid().ToString('B'); GptType = '{ebd0a0a2-b9e5-4433-87c0-68b6b72699c7}'
            MbrType = [uint16]12; IsBoot = $false; IsSystem = $false
        }
        Media = [pscustomobject]@{
            Number = [uint32]5; FriendlyName = 'Simulated card'; SerialNumber = 'fixture'
            Size = [uint64]$Bytes; BusType = 'USB'; UniqueId = 'fixture-5'; Path = 'fixture://card5'
            LogicalSectorSize = [uint32]512; PartitionStyle = 'GPT'; NumberOfPartitions = [uint32]1
            Guid = [guid]::NewGuid().ToString('B'); Signature = [uint32]1234567
            IsBoot = $false; IsSystem = $false; IsClustered = $false; IsOffline = $false; IsReadOnly = $false
        }
    }
    $options = @{ ImagePath = $imageFile; DiskNumber = 5; WarningAction = 'SilentlyContinue' }
    if ($Compact) { $options.ProvisionOnConsole = $true }
    switch ($Fault) {
        'validate' { $options.ValidateOnly = $true }
        'dry-run' { $options.WhatIf = $true }
        'selection' { $options.Remove('DiskNumber') }
        'delayed' { $options.Remove('DiskNumber') }
        'mbr' { $trial.Media.PartitionStyle = 'MBR' }
        'mbr-identity' { $trial.Media.PartitionStyle = 'MBR' }
        'mbr-reinitialized' { $trial.Media.PartitionStyle = 'MBR' }
        { $_ -in 'mbr-empty','mbr-zero','mbr-disagrees','mbr-no-count','mbr-switched' -or
            $_ -like 'mbr-sector-*' } {
            $trial.Media.PartitionStyle = 'MBR'
            $trial.Media.NumberOfPartitions = 0
            if ($Fault -eq 'mbr-zero') { $trial.Media.Signature = [uint32]0 }
        }
        'unknown' { $trial.Media.PartitionStyle = 'Unrecognized' }
        'missing-id' { $trial.Media.Guid = [guid]::Empty.ToString('B') }
        'missing-part' { $trial.Media.NumberOfPartitions = 2 }
        'wrong-disk' { $trial.Existing.DiskNumber = 4 }
        'system-part' { $trial.Existing.IsSystem = $true }
        'raw-part' { $trial.Media.PartitionStyle = 'RAW' }
        'gpt-empty' { $trial.Media.NumberOfPartitions = 0 }
        'raw' { $trial.Media.PartitionStyle = 'RAW'; $trial.Media.NumberOfPartitions = 0; $trial.Media.BusType = 'SD' }
    }
    $messages = [Collections.Generic.List[string]]::new()
    try {
        & $entry @options | ForEach-Object { $messages.Add([string]$_) }
        if ($ErrorText) { throw "Missing refusal for $Fault." }
    } catch {
        if (-not $ErrorText -or $_.Exception.Message -notmatch $ErrorText) { throw }
    }
    $events = $trial.Events -join ','
    Assert-Condition ($events -ceq $Expected) "$Fault saw operations '$events', expected '$Expected'"
    if ($trial.Card) { Assert-Condition $trial.Card.Closed "$Fault left a stream open" }
    if ($Fault -like 'mbr-sector-*') {
        Assert-Condition ($trial.Card.MbrRead -and $trial.Card.Written -eq 0) "$Fault wrote after an invalid MBR"
    }
    if ($Fault -in 'validate', 'dry-run', 'elevation') {
        Assert-Condition ($trial.Queries -eq 0) "$Fault touched a disk"
    }
    if ($Fault -eq 'delayed') { Assert-Condition $trial.Waited 'refresh was never retried' }
    $success = $Expected.EndsWith('folders') -and -not $ErrorText
    Assert-Condition (([bool]($messages -match 'readback and FAT32 verification passed')) -eq $success) "$Fault completion message"
    if ($Compact) {
        Assert-Condition (!$trial.Formatted -and !$trial.FormatterChecks -and !$trial.Folders.Count) 'PC modified compact ROMS'
        $finished = $Expected.EndsWith('open') -and !$ErrorText
        Assert-Condition (([bool]($messages -match 'Compact image and blank setup areas verified')) -eq $finished) "$Fault compact result"
        if ($finished) {
            $card = $trial.Card
            Assert-Condition ($card.Flushed -and $card.ReadBack -eq $card.Written) 'incomplete compact readback'
            Assert-Condition ([BitConverter]::ToInt64($card.Primary,544) -eq 559999) 'primary GPT prematurely expanded'
            Assert-Condition ([BitConverter]::ToInt64($card.Primary,1024+5*128+40) -eq 559966) 'ROMS prematurely expanded'
            if ($Bytes -le 64GB) {
                Assert-Condition ($card.Written -eq 286720000+33*512) 'unexpected compact write range'
            } else {
                Assert-Condition ($card.Written -gt 286720000+33*512) 'large-card setup area omitted'
            }
        }
    }
    if ($success) {
        Assert-Condition ($trial.Folders.Count -eq 21 -and $trial.Folders.Contains('Roms\Nintendo - Game Boy')) 'missing game folders'
    }
    $script:passed++
}

$passed = 0
$stage = Join-Path ([IO.Path]::GetTempPath()) ('retron installer ' + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $stage) { throw 'Expected a new test directory.' }
$flash = Join-Path $stage 'flash'
$build = Join-Path $stage 'build'
$entry = Join-Path $flash 'Flash-RetronSQ.ps1'
$import = Join-Path $flash 'FlashHelpers.ps1'
$toolCopy = Join-Path $build 'release_image.py'
$placeholder = Join-Path $flash 'fat32format.exe'

# Restrict the test to its own commands. Never resolve a Storage module command
# as a fallback, even when a test double has been accidentally removed.
$null = Get-Command ConvertFrom-Json, Format-Table, Format-List, Get-FileHash, Get-Item, Write-Warning
$PSModuleAutoLoadingPreference = 'None'
foreach ($name in 'Get-Disk','Get-RetronReader','Get-Volume','Get-Partition','Clear-Disk','Update-Disk',
    'Open-RetronDiskStream','Add-PartitionAccessPath','Format-Volume','Set-Volume','Invoke-RetronFat32Formatter',
    'Initialize-RetronFolder','Read-Host','Assert-RetronAdministrator','Assert-RetronFormatter') {
    $cmd = Get-Command $name
    if ($cmd.CommandType -ne 'Function' -or $cmd.ScriptBlock.File -cne $PSCommandPath) {
        throw "Test double missing for $name."
    }
}
try {
    [void][IO.Directory]::CreateDirectory($flash)
    [void][IO.Directory]::CreateDirectory($build)
    [IO.File]::Copy((Join-Path $source 'Flash-RetronSQ.ps1'), $entry)
    [IO.File]::Copy((Join-Path $repo 'scripts\build\release_image.py'), $toolCopy)
    # The actual helper functions were loaded above, before installing doubles.
    [IO.File]::Open($import, 'CreateNew').Dispose()
    [IO.File]::Open($placeholder, 'CreateNew').Dispose()
    $write = 'clear,open'
    $letter = "$write,letter"
    $native = "$letter,native"
    $large = "$letter,large"
    foreach ($changed in 'gpt-identity','mbr-identity','new-partition','resized','changed-style') {
        Test-InstallCase $changed '' 'layout changed'
    }
    Test-InstallCase 'validate' ''
    Test-InstallCase 'dry-run' ''
    Test-InstallCase 'elevation' '' 'requires elevation'
    Test-InstallCase 'selection' '' 'Invalid disk selection'
    Test-InstallCase 'unknown' '' 'Unrecognized partition style'
    Test-InstallCase 'missing-id' '' 'Missing GPT disk identifier'
    Test-InstallCase 'missing-part' '' 'all existing partitions'
    Test-InstallCase 'wrong-disk' '' 'inconsistent, boot or system partition'
    Test-InstallCase 'system-part' '' 'inconsistent, boot or system partition'
    Test-InstallCase 'raw-part' '' 'Unexpected partitions on a RAW disk'
    Test-InstallCase 'source' '' 'different, identifiable disk'
    Test-InstallCase 'cancel' ''
    Test-InstallCase 'swapped' '' 'Target changed'
    Test-InstallCase 'formatter' '' 'formatter checksum mismatch' 64GB
    Test-InstallCase 'clear' 'clear' 'Simulated clear failure'
    Test-InstallCase 'stale' 'clear' 'empty RAW disk'
    Test-InstallCase 'gpt-disagrees' 'clear' 'Independent partition count'
    Test-InstallCase 'gpt-no-count' 'clear' 'Independent partition count'
    Test-InstallCase 'gpt-switched' 'clear' 'Empty disk identity'
    Test-InstallCase 'mbr-after' 'clear' 'Unexpected partition style'
    Test-InstallCase 'mbr-zero' '' 'missing disk ID'
    Test-InstallCase 'mbr-disagrees' '' 'Independent partition count'
    Test-InstallCase 'mbr-no-count' '' 'Independent partition count'
    Test-InstallCase 'mbr-switched' '' 'Empty disk identity'
    Test-InstallCase 'mbr-sector-id' 'open' 'Empty MBR signature'
    Test-InstallCase 'mbr-sector-end' 'open' 'Empty MBR signature'
    Test-InstallCase 'mbr-sector-short' 'open' 'Empty MBR signature'
    Test-InstallCase 'mbr-sector-used' 'open' 'Nonempty MBR partition'
    Test-InstallCase 'mbr-sector-reserved' 'open' 'Nonempty MBR partition'
    Test-InstallCase 'write' $write 'Simulated write error'
    Test-InstallCase 'flush' $write 'Simulated flush error'
    Test-InstallCase 'body' $write 'body readback mismatch'
    Test-InstallCase 'backup' $write 'table readback mismatch'
    Test-InstallCase 'replaced' $write 'Target changed'
    Test-InstallCase 'partition' $write 'does not match'
    Test-InstallCase 'no-letter' $letter 'no usable drive letter'
    Test-InstallCase 'remap' $letter 'Drive letter does not uniquely'
    Test-InstallCase 'changed-tool' $letter 'formatter checksum mismatch' 64GB
    Test-InstallCase 'format' $native 'Simulated format error'
    Test-InstallCase 'filesystem' $native 'one FAT32 volume'
    Test-InstallCase 'large-format' $large 'Simulated external format error' 64GB
    Test-InstallCase 'label' "$large,label" 'volume verification failed' 64GB
    Test-InstallCase 'folders' "$native,folders" 'Simulated folder error'
    Test-InstallCase 'raw' 'open,letter,native,folders'
    Test-InstallCase 'gpt-empty' 'open,letter,native,folders'
    Test-InstallCase 'gpt-after' "$native,folders"
    Test-InstallCase 'mbr' "$native,folders"
    Test-InstallCase 'mbr-reinitialized' "$native,folders"
    Test-InstallCase 'mbr-empty' 'open,letter,native,folders'
    Test-InstallCase 'assigned' "$write,native,folders"
    Test-InstallCase 'delayed' "$native,folders"
    Test-InstallCase 'large' "$large,label,folders" '' 64GB
    if ((Get-Content -LiteralPath "$imageFile.json" -Raw | ConvertFrom-Json).edition -eq 'universal') {
        Test-InstallCase 'validate' '' -Compact
        Test-InstallCase 'dry-run' '' -Compact
        Test-InstallCase 'cancel' '' -Compact
        Test-InstallCase 'swapped' '' 'Target changed' -Compact
        Test-InstallCase 'mbr-identity' '' 'layout changed' -Compact
        Test-InstallCase 'write' $write 'Simulated write error' -Compact
        Test-InstallCase 'flush' $write 'Simulated flush error' -Compact
        Test-InstallCase 'compact-image' $write 'Compact image readback mismatch' -Compact
        Test-InstallCase 'backup' $write 'zero verification' 64GB -Compact
        Test-InstallCase 'compact-fat' $write 'zero verification' 512GB -Compact
        Test-InstallCase 'mbr-reinitialized' $write '' 15634268160 -Compact
        Test-InstallCase 'raw' 'open' '' 1GB -Compact
        Test-InstallCase 'large' $write '' 64GB -Compact
        Test-InstallCase 'large' $write '' 512GB -Compact
    } else {
        Test-InstallCase 'standard' '' 'Image rejected' -Compact
    }
    Write-Output "$passed installer scenarios passed. No physical device or formatter was used."
} finally {
    # Only these fixture files and empty directories belong to this test.
    foreach ($file in $entry, $import, $placeholder, $toolCopy) {
        if ([IO.File]::Exists($file)) { [IO.File]::Delete($file) }
    }
    foreach ($directory in $flash, $build, $stage) {
        if ([IO.Directory]::Exists($directory)) { [IO.Directory]::Delete($directory) }
    }
}
