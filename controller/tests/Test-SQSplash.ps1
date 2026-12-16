#Requires -Version 5.1
# Use only repository images. No camera or console is opened by this test.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Add-Type -AssemblyName System.Drawing
if (-not ('RetroNSQ.SplashMeter' -as [type])) {
    Add-Type -Path (Join-Path $root 'controller/SplashMeter.cs')
}
function Read-SqTestFrame([string]$RelativePath) {
    $bitmap = [Drawing.Bitmap]::new((Join-Path $root $RelativePath))
    try {
        $w = $bitmap.Width
        $h = $bitmap.Height
        $pixels = [byte[]]::new(4*$w*$h)
        $area = [Drawing.Rectangle]::new(0,0,$w,$h)
        $data = $bitmap.LockBits($area, [Drawing.Imaging.ImageLockMode]::ReadOnly, [Drawing.Imaging.PixelFormat]::Format32bppArgb)
        try { [Runtime.InteropServices.Marshal]::Copy($data.Scan0, $pixels, 0, $pixels.Length) }
        finally { $bitmap.UnlockBits($data) }
        return [pscustomobject]@{ Data=$pixels; Width=$w; Height=$h }
    }
    finally { $bitmap.Dispose() }
}
$logo = Read-SqTestFrame 'cfw/overlay/etc/sq-unleashed.png'
$check = Read-SqTestFrame 'docs/sq-check-example.png'
$meter = [RetroNSQ.SplashMeter]::new()
function Add-SqTestFrame($Frame, [int]$Tick) {
    $meter.Observe($Tick / 8.0, $Frame.Data, $Frame.Width, $Frame.Height)
}
foreach ($n in 0..4) {
    if (Add-SqTestFrame $logo $n) { throw 'Already visible logo timed without a start.' }
}
if ($meter.Ready) { throw 'A logo was treated as a baseline.' }
foreach ($n in 5..11) {
    if (Add-SqTestFrame $check $n) { throw 'False match on SQ Check.' }
}
if (-not $meter.Ready -or $meter.Hits) { throw 'Missing baseline.' }
[void](Add-SqTestFrame $logo 12)
[void](Add-SqTestFrame $check 13)
if ($meter.Hits) { throw 'A single flash qualified.' }
foreach ($n in 14..38) {
    if (Add-SqTestFrame $logo $n) { throw 'Unfinished interval measured.' }
}
foreach ($n in 39..40) {
    if (Add-SqTestFrame $check $n) { throw 'Insufficient end samples.' }
}
if (-not (Add-SqTestFrame $check 41) -or $meter.Hits -ne 25 -or
    $meter.Span -ne 3 -or $meter.MaxGap -ne 0.125) { throw 'Incorrect timing.' }
$meter = [RetroNSQ.SplashMeter]::new()
foreach ($n in 0..3) { [void](Add-SqTestFrame $check $n) }
foreach ($n in 4..7) { [void](Add-SqTestFrame $logo $n) }
$rejected = $false
try { [void](Add-SqTestFrame $logo 15) }
catch [System.Management.Automation.MethodInvocationException] {
    if ($_.Exception.InnerException -isnot [InvalidOperationException]) { throw }
    $rejected = $true
}
if (-not $rejected) { throw 'A gap in the capture was accepted.' }
'SQ splash timing passed with the release artwork, SQ Check, partial intervals and a dropped-frame gap.'
