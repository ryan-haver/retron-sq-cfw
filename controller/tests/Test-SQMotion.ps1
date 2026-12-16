#Requires -Version 5.1
# Numeric fixtures only. No camera, game files or USB devices.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (-not ('RetroNSQ.MotionMeter' -as [type])) {
    Add-Type -Path (Join-Path $root 'controller/MotionMeter.cs')
}

function Read-SqFixtureTick {
    [RetroNSQ.MotionMeter]::Locate($pixels, $width, $height, $systemName, $crop)
}

# The sample values approximate a bright rail and a single compact mark.
# Use fixed, independently rounded centers so the forward calculation
# cannot simply undo a bug in the fitted inverse.
function Set-SqFixtureSignal([int]$Center, [int]$HalfWidth, [int]$Below, [byte]$Green) {
    $begin = [int](($Center - $HalfWidth) * $scale)
    $end = [int](($Center + $HalfWidth) * $scale)
    for ($x = $begin; $x -le $end; $x++) {
        $y = $oy + [int](($intercept + $Below) * $scale - $x * 0.1)
        $pixel = 4 * ($y * $width + $ox + $x) + 1
        for ($k = -4; $k -le 4; $k++) {
            $pixels[$pixel + 4*$k*$width] = $Green
        }
    }
}

$scale = 1278.0 / 620
$cases = 0
foreach ($crop in $true,$false) {
    if ($crop) { $width=1278; $height=892; $ox=0; $oy=0 }
    else { $width=1920; $height=1080; $ox=237; $oy=76 }
    $pixels = [byte[]]::new($width * $height * 4)
    foreach ($systemName in 'GB','GBC','NES','SNES') {
        if ($systemName.StartsWith('GB')) {
            $intercept = 305
            $railOffset = 30
            $xs = @(148,172,196,219,243,266,289,312,334,356,379,401,423,444,466)
        }
        elseif ($systemName -eq 'NES') {
            $intercept = 297
            $railOffset = 17
            $xs = @(199,215,231,247,263,279,294,310,326,341,357,372,387,402,417)
        }
        else {
            $intercept = 297
            $railOffset = 17
            $xs = @(197,213,230,246,262,278,294,310,326,342,358,374,389,405,420)
        }
        foreach ($i in 0..14) {
            [Array]::Clear($pixels, 0, $pixels.Length)
            Set-SqFixtureSignal $xs[$i] 10 0 (185 + ($i % 3) * 32)
            if ((Read-SqFixtureTick) -ne -1) { throw 'Mark without rail accepted' }
            Set-SqFixtureSignal 310 160 $railOffset 160
            $actual = Read-SqFixtureTick
            if ([Math]::Abs($i - $actual) -gt 0.2) { throw "Expected $systemName tick $i, saw $actual" }
            $cases++
        }
        Set-SqFixtureSignal $xs[0] 10 0 230
        if ((Read-SqFixtureTick) -ne -1) { throw 'Two conflicting marks accepted' }
    }
}
[Array]::Clear($pixels, 0, $pixels.Length)
if ((Read-SqFixtureTick) -ne -1) { throw 'Blank frame accepted' }
foreach ($invalid in @(
    { [RetroNSQ.MotionMeter]::Locate($pixels, 1920, 1080, 'GBA', $false) },
    { [RetroNSQ.MotionMeter]::Locate($pixels, 1920, 1080, 'NES', $true) },
    { [RetroNSQ.MotionMeter]::Locate([byte[]]::new(16), 1920, 1080, 'NES', $false) }
)) {
    try { & $invalid; throw 'Invalid input accepted' }
    catch [ArgumentException] { }
}
"Verified $cases rail positions plus missing rails, blank frames, conflicting marks and invalid inputs."
