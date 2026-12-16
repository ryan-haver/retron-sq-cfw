# Shared with the file-backed tests. Loading this file performs no device I/O.
function Assert-RetronAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'A real flash requires an elevated Windows PowerShell session.'
    }
}

function Open-RetronDiskStream($Disk) {
    # Use the verified device path. Never derive a path from the disk number.
    return [IO.File]::Open($Disk.Path, 'Open', 'ReadWrite', 'None')
}

function Invoke-RetronFat32Formatter([string]$Path, [ValidatePattern('^[A-Z]$')][string]$Letter) {
    'y' | & $Path '-c64' "$($Letter):"
    if ($LASTEXITCODE -ne 0) { throw "Bundled FAT32 tool failed ($LASTEXITCODE)." }
}

function Initialize-RetronFolder([ValidatePattern('^[A-Z]$')][string]$Letter, [string]$Folder) {
    [void][IO.Directory]::CreateDirectory("$($Letter):\$Folder")
}

function Assert-RetronTarget($Disk, $Original = $null) {
    if ($null -eq $Disk -or $Disk.BusType -notin @('SD', 'USB') -or
        $Disk.IsBoot -ne $false -or $Disk.IsSystem -ne $false -or
        ($Disk.PSObject.Properties['BootFromDisk'] -and $Disk.BootFromDisk) -or
        $Disk.IsOffline -ne $false -or $Disk.IsReadOnly -ne $false -or
        $Disk.IsClustered -ne $false -or $Disk.LogicalSectorSize -ne 512 -or
        $Disk.Size -lt 1GB -or $Disk.Size -ge 1TB -or $Disk.Size % 512 -ne 0 -or
        [string]::IsNullOrWhiteSpace($Disk.UniqueId) -or
        [string]::IsNullOrWhiteSpace($Disk.Path)) {
        throw 'Refusing an unidentified, ineligible, offline, system or read-only disk.'
    }
    if ($null -ne $Original) {
        foreach ($key in 'Number', 'UniqueId', 'Path', 'SerialNumber', 'Size', 'BusType', 'FriendlyName') {
            if ($Disk.$key -cne $Original.$key) { throw "Target changed ($key). Aborting." }
        }
    }
}

function Get-RetronReader([int]$Number) {
    Get-CimInstance Win32_DiskDrive -Filter "Index = $Number" -ErrorAction Stop
}

function Assert-RetronEmptyDisk($Disk, $Original = $null) {
    if ($null -eq $Disk.NumberOfPartitions -or $Disk.NumberOfPartitions -ne 0) {
        throw 'Expected an empty RAW disk or an independently verified empty partition table.'
    }
    if ($Disk.PartitionStyle -eq 'RAW') { return }
    # Windows can reinitialize an empty table immediately after Clear-Disk.
    # An MBR signature may be regenerated. Only accept MBR for an MBR
    # target, then verify the sector again through the exclusive handle.
    $gpt = $Disk.PartitionStyle -eq 'GPT' -and [guid]$Disk.Guid -ne [guid]::Empty
    $mbr = $Disk.PartitionStyle -eq 'MBR' -and $null -ne $Original -and
        $Original.PartitionStyle -eq 'MBR' -and $null -ne $Disk.Signature -and
        [uint32]$Disk.Signature -ne 0
    if (-not ($gpt -or $mbr)) {
        throw 'Unexpected partition style or missing disk ID after clearing.'
    }
    $drives = @(Get-RetronReader $Disk.Number)
    if ($drives.Count -ne 1 -or $drives[0].Index -ne $Disk.Number -or
        $null -eq $drives[0].Partitions -or $drives[0].Partitions -ne 0) {
        throw 'Independent partition count did not confirm an empty disk.'
    }
}

function Assert-RetronEmptyMbr([IO.Stream]$Stream, [uint32]$Signature) {
    $sector = [byte[]]::new(512)
    $Stream.Position = 0
    if ($Stream.Read($sector, 0, 512) -ne 512 -or $Signature -eq 0 -or
        [BitConverter]::ToUInt32($sector, 440) -ne $Signature -or
        $sector[510] -ne 0x55 -or $sector[511] -ne 0xaa) {
        throw 'Empty MBR signature or sector changed before writing.'
    }
    # Include reserved bytes and every byte of all four partition entries.
    # Windows can populate the bootstrap area at bytes 0 through 439.
    for ($index = 444; $index -lt 510; $index++) {
        if ($sector[$index] -ne 0) { throw 'Nonempty MBR partition table before writing.' }
    }
}

function Get-RetronTarget([int]$Number, $Original = $null) {
    $devices = @(Get-Disk -Number $Number -ErrorAction Stop)
    if ($devices.Count -ne 1 -or $devices[0].Number -ne $Number) {
        throw "Disk $Number is not uniquely identifiable."
    }
    $disk = $devices[0]
    Assert-RetronTarget $disk $Original
    if ($disk.BusType -eq 'USB') {
        # USB also includes fixed backup drives. Require removable-media capability.
        $drives = @(Get-RetronReader $Number)
        if ($drives.Count -ne 1 -or $drives[0].Capabilities -notcontains 7) {
            throw 'This USB device does not report removable media.'
        }
    }
    return $disk
}

function Get-RetronMediaLayout($Disk) {
    # The reader can expose one serial/UniqueId for many cards. Compare the
    # media's own partition metadata as well, before the first destructive step.
    $count = $Disk.NumberOfPartitions
    if ($null -eq $count) { throw 'Cannot determine the existing partition count.' }
    $style = [string]$Disk.PartitionStyle
    switch ($style) {
        'RAW' {
            if ($count -ne 0) { throw 'Unexpected partitions on a RAW disk.' }
            return 'RAW'
        }
        'GPT' {
            $id = [guid]$Disk.Guid
            if ($id -eq [guid]::Empty) { throw 'Missing GPT disk identifier.' }
        }
        'MBR' {
            if ($null -eq $Disk.Signature) { throw 'Missing MBR disk signature.' }
            $id = [uint32]$Disk.Signature
        }
        default { throw 'Unrecognized partition style.' }
    }
    $parts = @()
    if ($count -gt 0) {
        $parts = @(Get-Partition -DiskNumber $Disk.Number -ErrorAction Stop | Sort-Object PartitionNumber)
    }
    if ($parts.Count -ne $count) { throw 'Cannot identify all existing partitions.' }
    $previous = 0
    $rows = foreach ($part in $parts) {
        if ($part.DiskNumber -ne $Disk.Number -or $part.PartitionNumber -le $previous -or
            $null -eq $part.Offset -or $part.Size -le 0 -or $part.Offset + $part.Size -gt $Disk.Size -or
            $part.IsBoot -ne $false -or $part.IsSystem -ne $false) {
            throw 'Refusing an inconsistent, boot or system partition.'
        }
        $previous = $part.PartitionNumber
        $kind = if ($style -eq 'GPT') { "$([guid]$part.Guid)/$([guid]$part.GptType)" }
                else { [string]$part.MbrType }
        "$previous/$($part.Offset)/$($part.Size)/$kind"
    }
    return "$style/$id/$count/" + ($rows -join '|')
}

function Assert-RetronSource([string]$Path, $Disk) {
    $volumes = @(Get-Volume -FilePath $Path -ErrorAction Stop)
    if ($volumes.Count -ne 1) { throw "Cannot identify source volume for $Path." }
    $parts = @(Get-Partition -Volume $volumes[0] -ErrorAction Stop)
    if ($parts.Count -ne 1 -or $null -eq $parts[0].DiskNumber -or $parts[0].DiskNumber -eq $Disk.Number) {
        throw 'The image, scripts and tools must be on a different, identifiable disk.'
    }
}

function Assert-RetronPartitionTable($Partitions, $Plan, [int]$Number) {
    if ($Partitions.Count -ne 6 -or $Plan.partitions.Count -ne 6) {
        throw 'Expected exactly six GPT partitions.'
    }
    foreach ($expected in $Plan.partitions) {
        $matchesForNumber = @($Partitions | Where-Object { $_.PartitionNumber -eq $expected.number })
        if ($matchesForNumber.Count -ne 1) { throw "Missing or duplicate $($expected.name) partition." }
        $item = $matchesForNumber[0]
        if ($item.DiskNumber -ne $Number -or $item.Offset -ne $expected.offset -or
            $item.Size -ne $expected.size -or [guid]$item.Guid -ne [guid]$expected.guid -or
            [guid]$item.GptType -ne [guid]$expected.type -or $item.IsBoot -ne $false -or
            $item.IsSystem -ne $false) {
            throw "Partition $($expected.number) does not match the verified image."
        }
    }
}

function Get-RetronRomsPartition($Original, $Plan) {
    $target = Get-RetronTarget $Original.Number $Original
    if ($target.PartitionStyle -ne 'GPT' -or $target.NumberOfPartitions -ne 6) {
        throw 'Expected the verified six-partition GPT on the selected disk.'
    }
    $parts = @(Get-Partition -DiskNumber $target.Number -ErrorAction Stop)
    Assert-RetronPartitionTable $parts $Plan $target.Number
    return ($parts | Where-Object { $_.PartitionNumber -eq 6 })
}

function Get-RetronLetter($Original, $Plan) {
    $roms = Get-RetronRomsPartition $Original $Plan
    $letter = [string]$roms.DriveLetter
    if ($letter -notmatch '^[A-Z]$') { throw 'ROMS has no usable drive letter.' }
    $mapped = @(Get-Partition -DriveLetter $letter -ErrorAction Stop)
    if ($mapped.Count -ne 1 -or $mapped[0].DiskNumber -ne $Original.Number -or
        $mapped[0].PartitionNumber -ne 6 -or $mapped[0].Offset -ne $roms.Offset -or
        $mapped[0].Size -ne $roms.Size -or [guid]$mapped[0].Guid -ne [guid]$roms.Guid -or
        [guid]$mapped[0].GptType -ne [guid]$roms.GptType -or
        $mapped[0].DriveLetter -ne $letter) {
        throw 'Drive letter does not uniquely identify the verified ROMS partition.'
    }
    return $letter
}

function Get-RetronFatVolume($Original, $Plan) {
    $roms = Get-RetronRomsPartition $Original $Plan
    $volumes = @(Get-Volume -Partition $roms -ErrorAction Stop)
    if ($volumes.Count -ne 1 -or $volumes[0].FileSystem -ne 'FAT32' -or
        $volumes[0].DriveLetter -ne (Get-RetronLetter $Original $Plan)) {
        throw 'Expected one FAT32 volume on the verified ROMS partition.'
    }
    return $volumes[0]
}

function Assert-RetronFormatter([string]$Path) {
    $expected = 'D5320A127374AF23139730F0D01AEE8195E5FE15B63C35D48D80930ABBF7F5CB'
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw 'Missing optional fat32format.exe. See docs/FLASHING-GUIDE.md. No download or fallback is attempted.'
    }
    if ((Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) {
        throw 'FAT32 tool checksum mismatch. No download or fallback is attempted.'
    }
}

function Get-RetronRegionHash([IO.Stream]$Stream, [long]$Offset, [long]$Length) {
    if ($Offset -lt 0 -or $Length -lt 0) { throw 'Invalid hash range.' }
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $Stream.Position = $Offset
        $buffer = [byte[]]::new(1MB)
        while ($Length -gt 0) {
            $count = $Stream.Read($buffer, 0, [int][Math]::Min([long]$buffer.Length, $Length))
            if ($count -le 0) { throw 'Short read during image verification.' }
            [void]$hash.TransformBlock($buffer, 0, $count, $null, 0)
            $Length -= $count
        }
        [void]$hash.TransformFinalBlock([byte[]]::new(0), 0, 0)
        return [BitConverter]::ToString($hash.Hash).Replace('-', '').ToLowerInvariant()
    } finally {
        $hash.Dispose()
    }
}

function Get-RetronGptCrc32([byte[]]$Bytes, [int]$Offset, [int]$Length) {
    # PS 5.1 has no built-in CRC32 primitive. Use positive 64-bit values so
    # right shifts have identical behavior on both PowerShell versions.
    $table = [long[]]::new(256)
    for ($i = 0; $i -lt 256; $i++) {
        $v = [long]$i
        for ($j = 0; $j -lt 8; $j++) {
            if ($v -band 1) { $v = ($v -shr 1) -bxor 3988292384L }
            else { $v = $v -shr 1 }
        }
        $table[$i] = $v
    }
    $crc = 4294967295L
    for ($i = $Offset; $i -lt $Offset + $Length; $i++) {
        $crc = ($crc -shr 8) -bxor $table[($crc -bxor $Bytes[$i]) -band 255]
    }
    return ($crc -bxor 4294967295L)
}

function Assert-RetronGptHeader([byte[]]$Header, [long]$Last, [long]$ArrayLba, [long]$ArrayCrc) {
    $expected = [BitConverter]::ToUInt32($Header, 16)
    [Array]::Clear($Header, 16, 4)
    if ([BitConverter]::ToUInt32($Header, 8) -ne 65536 -or
        [BitConverter]::ToUInt32($Header, 12) -ne 92 -or
        [BitConverter]::ToInt64($Header, 40) -ne 34 -or
        [BitConverter]::ToInt64($Header, 48) -ne $Last - 33 -or
        [BitConverter]::ToInt64($Header, 72) -ne $ArrayLba -or
        [BitConverter]::ToUInt32($Header, 80) -ne 128 -or
        [BitConverter]::ToUInt32($Header, 84) -ne 128 -or
        [BitConverter]::ToUInt32($Header, 88) -ne $ArrayCrc -or
        (Get-RetronGptCrc32 $Header 0 92) -ne $expected) {
        throw 'Inconsistent GPT header, entry array or CRC.'
    }
}

function Assert-RetronPlan($Plan, [long]$TargetBytes, [long]$ImageBytes) {
    # Do these checks before confirmation and Clear-Disk. Malformed/truncated
    # output from the layout helper must never become a partly written disk.
    $primary = [Convert]::FromBase64String($Plan.primary)
    $backup = [Convert]::FromBase64String($Plan.backup)
    $last = [long]($TargetBytes / 512) - 1
    if ($TargetBytes % 512 -ne 0 -or $TargetBytes -lt $ImageBytes -or
        $ImageBytes -ne 286720000 -or $TargetBytes -ge 1TB -or
        $Plan.targetBytes -ne $TargetBytes -or $Plan.imageBytes -ne $ImageBytes -or
        $Plan.sha256 -notmatch '^[0-9a-fA-F]{64}$' -or $Plan.bodySha256 -notmatch '^[0-9a-fA-F]{64}$' -or
        $primary.Length -ne 34 * 512 -or $backup.Length -ne 33 * 512 -or
        $primary[510] -ne 85 -or $primary[511] -ne 170 -or $primary[450] -ne 238 -or
        [BitConverter]::ToUInt32($primary, 454) -ne 1 -or
        [BitConverter]::ToUInt32($primary, 458) -ne $last -or
        [Text.Encoding]::ASCII.GetString($primary, 512, 8) -cne 'EFI PART' -or
        [Text.Encoding]::ASCII.GetString($backup, 16384, 8) -cne 'EFI PART' -or
        [BitConverter]::ToInt64($primary, 536) -ne 1 -or
        [BitConverter]::ToInt64($primary, 544) -ne $last -or
        [BitConverter]::ToInt64($backup, 16408) -ne $last -or
        [BitConverter]::ToInt64($backup, 16416) -ne 1 -or
        [Convert]::ToBase64String($primary, 568, 16) -cne [Convert]::ToBase64String($backup, 16440, 16) -or
        [Convert]::ToBase64String($primary, 1024, 16384) -cne [Convert]::ToBase64String($backup, 0, 16384) -or
        $Plan.partitions.Count -ne 6 -or $Plan.partitions[5].name -cne 'ROMS') {
        throw 'Inconsistent target layout or partition tables.'
    }
    $crc = Get-RetronGptCrc32 $backup 0 16384
    Assert-RetronGptHeader $primary[512..603] $last 2 $crc
    Assert-RetronGptHeader $backup[16384..16475] $last ($last - 32) $crc
    $firstLba = @(8192, 16384, 22528, 38912, 116736, 425984)
    $lastLba = @(16383, 22527, 38911, 116735, 423966, ($last - 33))
    for ($index = 0; $index -lt 6; $index++) {
        $part = $Plan.partitions[$index]
        $entry = $index * 128
        $start = [BitConverter]::ToInt64($backup, $entry + 32)
        $end = [BitConverter]::ToInt64($backup, $entry + 40)
        if ($part.number -ne $index + 1 -or $start -ne $firstLba[$index] -or
            $end -ne $lastLba[$index] -or $part.offset -ne $start * 512 -or
            $part.size -ne ($end - $start + 1) * 512 -or
            [Text.Encoding]::Unicode.GetString($backup, $entry + 56, 72).TrimEnd([char]0) -cne $part.name -or
            [Convert]::ToBase64String($backup, $entry, 16) -cne [Convert]::ToBase64String(([guid]$part.type).ToByteArray()) -or
            [Convert]::ToBase64String($backup, $entry + 16, 16) -cne [Convert]::ToBase64String(([guid]$part.guid).ToByteArray())) {
            throw 'Inconsistent partition metadata or bounds in the target layout.'
        }
    }
}

function Get-RetronSetupEnd($Plan) {
    # Same geometry as layout_fat() in cfw/hardware/sq_provision.c. On
    # large cards the second FAT can extend beyond the compact image.
    $size = [long]$Plan.targetBytes
    $first = 425984L
    if ($size -lt 1GB -or $size -ge 1TB -or $size % 512 -ne 0 -or
        $Plan.imageBytes -ne 286720000 -or $Plan.partitions[5].offset -ne $first * 512) {
        throw 'Invalid console setup geometry.'
    }
    $count = [long]($size / 512) - $first - 33
    $spc = if ($count -le 16777216) { 8 } elseif ($count -le 33554432) { 16 }
           elseif ($count -le 67108864) { 32 } else { 64 }
    $fat = [long][Math]::Ceiling(($count - 32 + 2 * $spc) / (128 * $spc + 2))
    $end = ($first + 32 + 2 * $fat + 10 * $spc) * 512
    if ($end -ge $size - 33 * 512) { throw 'No room for console setup metadata.' }
    return [Math]::Max([long]$Plan.imageBytes, [long]$end)
}

function Write-RetronCompact([IO.Stream]$Image, [IO.Stream]$Destination, $Plan) {
    $end = Get-RetronSetupEnd $Plan
    if ($Image.Length -ne $Plan.imageBytes) { throw 'Compact image size changed.' }
    $tail = [long]$Plan.targetBytes - 33 * 512
    $blank = [byte[]]::new(1MB)
    # Only a confirmed, empty target reaches this point. Clear stale GPT
    # metadata and any extra FAT area, never the entire physical card.
    $Destination.Position = $tail
    $Destination.Write($blank, 0, 33 * 512)
    $Destination.Position = $Image.Length
    while ($Destination.Position -lt $end) {
        $count = [int][Math]::Min([long]$blank.Length, ($end - $Destination.Position))
        $Destination.Write($blank, 0, $count)
    }
    # Publish the primary GPT last. Preserve the compact backup at the
    # image boundary so first boot can verify both originals.
    $buffer = [byte[]]::new(1MB)
    $Image.Position = $buffer.Length
    $Destination.Position = $buffer.Length
    while ($Image.Position -lt $Image.Length) {
        $count = [int][Math]::Min([long]$buffer.Length, ($Image.Length - $Image.Position))
        if ($Image.Read($buffer, 0, $count) -ne $count) { throw 'Short compact image read.' }
        $Destination.Write($buffer, 0, $count)
    }
    $Image.Position = 0
    if ($Image.Read($buffer, 0, $buffer.Length) -ne $buffer.Length) { throw 'Short compact header read.' }
    $Destination.Position = 0
    $Destination.Write($buffer, 0, $buffer.Length)
    $Destination.Flush()
    if ($Destination -is [IO.FileStream]) { $Destination.Flush($true) }
    if ((Get-RetronRegionHash $Destination 0 $Image.Length) -ne $Plan.sha256) {
        throw 'Compact image readback mismatch.'
    }
    foreach ($region in @(@($tail, [long]$Plan.targetBytes), @($Image.Length, $end))) {
        $Destination.Position = $region[0]
        while ($Destination.Position -lt $region[1]) {
            $count = [int][Math]::Min([long]$buffer.Length, ($region[1] - $Destination.Position))
            if ($Destination.Read($buffer, 0, $count) -ne $count -or
                [Convert]::ToBase64String($buffer, 0, $count) -cne [Convert]::ToBase64String($blank, 0, $count)) {
                throw 'Console setup area failed zero verification.'
            }
        }
    }
}

function Write-RetronLayout([IO.Stream]$Image, [IO.Stream]$Destination, $Plan) {
    $primary = [Convert]::FromBase64String($Plan.primary)
    $backup = [Convert]::FromBase64String($Plan.backup)
    $bodyLength = $Plan.imageBytes - $primary.Length - $backup.Length
    $backupOffset = $Plan.targetBytes - $backup.Length
    if ($Image.Length -ne $Plan.imageBytes -or $Plan.targetBytes -lt $Image.Length -or
        $primary.Length -ne 34 * 512 -or $backup.Length -ne 33 * 512 -or $bodyLength -le 0) {
        throw 'Inconsistent image plan.'
    }
    # Only the two tables change. Do not copy the small disk's backup GPT into p6.
    $Image.Position = $primary.Length
    $Destination.Position = $primary.Length
    $buffer = [byte[]]::new(1MB)
    $remaining = [long]$bodyLength
    while ($remaining -gt 0) {
        $count = $Image.Read($buffer, 0, [int][Math]::Min([long]$buffer.Length, $remaining))
        if ($count -le 0) { throw 'Short read while copying image.' }
        $Destination.Write($buffer, 0, $count)
        $remaining -= $count
    }
    $Destination.Position = $backupOffset
    $Destination.Write($backup, 0, $backup.Length)
    $Destination.Position = 0
    $Destination.Write($primary, 0, $primary.Length)
    $Destination.Flush()
    if ($Destination -is [IO.FileStream]) { $Destination.Flush($true) }
    if ((Get-RetronRegionHash $Destination $primary.Length $bodyLength) -ne $Plan.bodySha256) {
        throw 'Image body readback mismatch. Stopping before format.'
    }
    foreach ($table in @(@(0, $primary), @($backupOffset, $backup))) {
        $bytes = $table[1]
        $readback = [byte[]]::new($bytes.Length)
        $Destination.Position = $table[0]
        if ($Destination.Read($readback, 0, $bytes.Length) -ne $bytes.Length -or
            [Convert]::ToBase64String($readback) -cne [Convert]::ToBase64String($bytes)) {
            throw 'Partition table readback mismatch. Stopping before format.'
        }
    }
}
