# No Storage cmdlets are called. All media are represented by objects and streams.
param([string]$ImagePath, [string]$OutputFile, [string]$FormatterPath)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root 'scripts/flash/FlashHelpers.ps1')

$script:passes = 0
function Assert-Refused([scriptblock]$Action, [string]$Pattern) {
    try {
        & $Action | Out-Null
    } catch {
        if ($_.Exception.Message -notmatch $Pattern) { throw }
        $script:passes++
        return
    }
    throw "Expected rejection matching $Pattern."
}

function Assert-Same($Actual, $Expected) {
    if ($Actual -cne $Expected) { throw "Expected $Expected, received $Actual." }
    $script:passes++
}

$disk = [pscustomobject]@{
    Number = 5; FriendlyName = 'fixture'; SerialNumber = 'mock'; Size = 4GB
    BusType = 'USB'; UniqueId = 'fixture-5'; Path = 'mock-path'; LogicalSectorSize = 512
    PartitionStyle = 'GPT'; NumberOfPartitions = 6
    IsBoot = $false; IsSystem = $false; IsReadOnly = $false; IsOffline = $false; IsClustered = $false
}
Assert-RetronTarget $disk
$boot = $disk.PSObject.Copy()
$boot | Add-Member -NotePropertyName BootFromDisk -NotePropertyValue $true
Assert-Refused { Assert-RetronTarget $boot } 'Refusing'
foreach ($property in 'IsSystem', 'IsBoot', 'IsReadOnly', 'IsOffline', 'IsClustered') {
    $other = $disk.PSObject.Copy()
    $other.$property = $true
    Assert-Refused { Assert-RetronTarget $other } 'Refusing'
}
foreach ($item in @(@('Size', 128MB), @('Size', 1TB), @('Size', (4GB+1)),
                    @('LogicalSectorSize', 4096), @('BusType', 'SATA'), @('UniqueId', ''), @('Path', ''))) {
    $other = $disk.PSObject.Copy()
    $other.($item[0]) = $item[1]
    Assert-Refused { Assert-RetronTarget $other } 'Refusing'
}
foreach ($property in 'UniqueId', 'Path', 'SerialNumber', 'FriendlyName') {
    $other = $disk.PSObject.Copy()
    $other.$property = 'replaced'
    Assert-Refused { Assert-RetronTarget $other $disk } 'Target changed'
}
$other = $disk.PSObject.Copy()
$other.Size = 8GB
Assert-Refused { Assert-RetronTarget $other $disk } 'Target changed'

$script:media = $disk
$script:capabilities = @(3, 7)
function Get-Disk {
    [CmdletBinding()]
    param($Number)
    if ($Number -ne 5) { throw 'Unexpected fixture disk requested.' }
    $script:media
}
function Get-RetronReader([int]$Number) {
    if ($Number -ne 5) { throw 'Unexpected fixture reader requested.' }
    [pscustomobject]@{Capabilities=$script:capabilities}
}
function Get-Partition {
    [CmdletBinding()]
    param($DiskNumber, $DriveLetter, $Volume)
    if ($DriveLetter) { return $script:letterMapping }
    if ($Volume) { return $script:sourcePartition }
    if ($DiskNumber -ne 5) { throw 'Unexpected fixture partition requested.' }
    $script:partitions
}
function Get-Volume {
    [CmdletBinding()]
    param($FilePath, $Partition)
    if ($Partition) { return $script:formatted }
    [pscustomobject]@{Path=$FilePath}
}

Assert-Same (Get-RetronTarget 5).Number 5
$script:capabilities = @(3)
Assert-Refused { Get-RetronTarget 5 } 'removable'
$script:capabilities = @(7)
$script:media = @($disk, $disk)
Assert-Refused { Get-RetronTarget 5 } 'uniquely identifiable'
$script:media = $disk
$script:sourcePartition = [pscustomobject]@{ DiskNumber = 5 }
Assert-Refused { Assert-RetronSource 'fixture' $disk } 'different'
$script:sourcePartition.DiskNumber = 2
Assert-RetronSource 'fixture' $disk

$tool = Join-Path $root 'scripts/build/release_image.py'
$layout = & python -B -c 'import json,sys,base64; sys.path.insert(0,sys.argv[1]); import release_image as r; d=4*1024**3; h,t,p=r.layout(d); b=lambda x:base64.b64encode(x).decode(); print(json.dumps(dict(partitions=p,primary=b(h),backup=b(t),targetBytes=d,imageBytes=r.SIZE,sha256=str(0)*64,bodySha256=str(1)*64)))' (Split-Path -Parent $tool)
if ($LASTEXITCODE) { throw 'Fixture layout failed.' }
$plan = $layout | ConvertFrom-Json
Assert-Same (Get-RetronGptCrc32 ([Text.Encoding]::ASCII.GetBytes('123456789')) 0 9) 3421780262L
Assert-RetronPlan $plan 4GB 286720000
Assert-Refused { Assert-RetronPlan $plan 8GB 286720000 } 'Inconsistent'
Assert-Refused { Assert-RetronPlan $plan 4GB 268435456 } 'Inconsistent'
foreach ($item in @(@('primary', 511), @('primary', 544), @('backup', 39), @('backup', 16408),
                    @('primary', 450), @('primary', 458), @('primary', 528), @('backup', 16400),
                    @('backup', 16462), @('primary', 568), @('primary', 600))) {
    $badPlan = $layout | ConvertFrom-Json
    $bytes = [Convert]::FromBase64String($badPlan.($item[0]))
    $bytes[$item[1]] = $bytes[$item[1]] -bxor 1
    $badPlan.($item[0]) = [Convert]::ToBase64String($bytes)
    Assert-Refused { Assert-RetronPlan $badPlan 4GB 286720000 } 'Inconsistent'
}
$badPlan = $layout | ConvertFrom-Json
$badPlan.partitions[5].offset += 512
Assert-Refused { Assert-RetronPlan $badPlan 4GB 286720000 } 'Inconsistent partition'
foreach ($field in 'type', 'guid', 'name') {
    $badPlan = $layout | ConvertFrom-Json
    $badPlan.partitions[0].$field = [guid]::Empty.ToString()
    Assert-Refused { Assert-RetronPlan $badPlan 4GB 286720000 } 'Inconsistent partition'
}
# Identical corruption of both arrays will evade a simple copy comparison.
$badPlan = $layout | ConvertFrom-Json
foreach ($table in 'primary', 'backup') {
    $bytes = [Convert]::FromBase64String($badPlan.$table)
    $entry = if ($table -eq 'primary') { 1024 } else { 0 }
    $bytes[$entry+3] = $bytes[$entry+3] -bxor 2
    $badPlan.$table = [Convert]::ToBase64String($bytes)
}
Assert-Refused { Assert-RetronPlan $badPlan 4GB 286720000 } 'CRC'
$badPlan = $layout | ConvertFrom-Json
$badPlan.bodySha256 = ''
Assert-Refused { Assert-RetronPlan $badPlan 4GB 286720000 } 'Inconsistent'
$script:partitions = @($plan.partitions | ForEach-Object {
    [pscustomobject]@{
        DiskNumber = 5; PartitionNumber = $_.number; Offset = $_.offset; Size = $_.size
        Guid = "{$($_.guid)}"; GptType = "{$($_.type)}"; IsSystem = $false; IsBoot = $false; DriveLetter = 'R'
    }
})
Assert-RetronPartitionTable $script:partitions $plan 5
Assert-Refused { Assert-RetronPartitionTable $script:partitions[0..4] $plan 5 } 'six GPT'
foreach ($item in @(@('Offset', 512), @('Size', 8GB), @('DiskNumber', 7), @('PartitionNumber', 3),
                    @('Guid', [guid]::Empty), @('GptType', [guid]::Empty), @('IsSystem', $true))) {
    $bad = $script:partitions.Clone()
    $bad[5] = $bad[5].PSObject.Copy()
    $bad[5].($item[0]) = $item[1]
    Assert-Refused { Assert-RetronPartitionTable $bad $plan 5 } 'does not match|duplicate'
}
$script:letterMapping = $script:partitions[5].PSObject.Copy()
Assert-Same (Get-RetronLetter $disk $plan) 'R'
$script:formatted = [pscustomobject]@{DriveLetter='R'; FileSystem='FAT32'}
Assert-Same (Get-RetronFatVolume $disk $plan).DriveLetter 'R'
$script:media = $disk.PSObject.Copy()
$script:media.PartitionStyle = 'RAW'
Assert-Refused { Get-RetronRomsPartition $disk $plan } 'six-partition'
$script:media = $disk
$script:formatted.DriveLetter = 'X'
Assert-Refused { Get-RetronFatVolume $disk $plan } 'one FAT32'
$script:formatted.DriveLetter = 'R'
$script:formatted.FileSystem = 'NTFS'
Assert-Refused { Get-RetronFatVolume $disk $plan } 'one FAT32'
$script:formatted.FileSystem = 'FAT32'
$script:formatted = @($script:formatted, $script:formatted)
Assert-Refused { Get-RetronFatVolume $disk $plan } 'one FAT32'
$script:letterMapping.DriveLetter = 'S'
Assert-Refused { Get-RetronLetter $disk $plan } 'Drive letter'
$script:letterMapping.DriveLetter = 'R'
$script:letterMapping.DiskNumber = 1
Assert-Refused { Get-RetronLetter $disk $plan } 'Drive letter'
if (!$FormatterPath) { $FormatterPath = Join-Path $root 'scripts/flash/fat32format.exe' }
if ($PSBoundParameters.ContainsKey('FormatterPath') -or (Test-Path -LiteralPath $FormatterPath -PathType Leaf)) {
    Assert-RetronFormatter $FormatterPath
} else {
    Assert-Refused { Assert-RetronFormatter $FormatterPath } 'Missing optional'
    Write-Output 'Optional PC formatter absent. Verified refusal instead.'
}
Assert-Refused { Assert-RetronFormatter $tool } 'checksum mismatch'

# Small stream tests cover a partial last buffer, table placement and bad readback.
$body = [byte[]]::new(1MB + 512)
$body[5] = 73
$header = [byte[]]::new(34 * 512)
$tail = [byte[]]::new(33 * 512)
$header[20] = 66
$tail[21] = 77
$src = [IO.MemoryStream]::new()
$dst = [IO.MemoryStream]::new()
try {
    foreach ($block in $header, $body, $tail) { $src.Write($block, 0, $block.Length) }
    $fixture = [pscustomobject]@{
        primary = [Convert]::ToBase64String($header); backup = [Convert]::ToBase64String($tail)
        imageBytes = $src.Length; targetBytes = $src.Length + 2MB
        bodySha256 = (Get-RetronRegionHash $src $header.Length $body.Length)
    }
    Write-RetronLayout $src $dst $fixture
    Assert-Same $dst.Length $fixture.targetBytes
    Assert-Same $dst.GetBuffer()[20] 66
    Assert-Same $dst.GetBuffer()[$header.Length+5] 73
    Assert-Same $dst.GetBuffer()[$dst.Length-$tail.Length+21] 77
    Assert-Same $dst.GetBuffer()[$src.Length-$tail.Length+21] 0
    Assert-Refused { Get-RetronRegionHash $src 0 ($src.Length+1) } 'Short read'
    Assert-Refused { Get-RetronRegionHash $src 0 -1 } 'Invalid hash range'
    $fixture.bodySha256 = 'bad'
    Assert-Refused { Write-RetronLayout $src $dst $fixture } 'readback mismatch'
    $fixture.imageBytes++
    Assert-Refused { Write-RetronLayout $src $dst $fixture } 'Inconsistent'
} finally {
    $src.Dispose()
    $dst.Dispose()
}

if ($ImagePath) {
    if (-not $OutputFile -or [IO.Path]::GetExtension($OutputFile) -ne '.fixture') {
        throw 'Supply a fresh, regular .fixture test output file.'
    }
    $imageFile = (Get-Item -LiteralPath $ImagePath).FullName
    $front = Join-Path $root 'scripts/flash/Flash-RetronSQ.ps1'
    & $front -ImagePath $imageFile -ValidateOnly
    & $front -ImagePath $imageFile -DiskNumber 5 -WhatIf
    $rawPlan = & python -B $tool verify $imageFile --target-bytes 335544320
    if ($LASTEXITCODE) { throw 'Test flash plan failed.' }
    $fullPlan = $rawPlan | ConvertFrom-Json
    Assert-RetronPlan $fullPlan 335544320 286720000
    $src = [IO.File]::OpenRead($imageFile)
    try {
        $dst = [IO.File]::Open($OutputFile, 'CreateNew', 'ReadWrite', 'None')
        try {
            Write-RetronLayout $src $dst $fullPlan
            Assert-Same $dst.Length 335544320
        } finally { $dst.Dispose() }
    } finally { $src.Dispose() }
}
Write-Output "$script:passes flash guard checks passed."
