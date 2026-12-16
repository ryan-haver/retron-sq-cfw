#Requires -Version 5.1
#Requires -PSEdition Desktop
<#
.SYNOPSIS
Read an SQ menu still, splash interval or Motion position trace from the Logitech BRIO.
.DESCRIPTION
Use Windows PowerShell 5.1. No microphone, recording or fallback video
source. -AsBase64 returns the cropped JPEG for an in-memory viewer.
-WideMenu includes the edges of the larger SQ 02 menu in the widescreen view.
-LeftMarginPercent extends the still to the left by up to eight percent of
the BRIO frame. Use 7 with -WideMenu if the menu cursor or host code is cut off.
-MeasureSplashSeconds sets a 3-240 second observation window. Start before
power-on. This mode returns timing data only and never writes a recording.
-MeasureMotionSeconds and -MotionSystem sample the rail on the calibrated
1920 by 1080 bench. Negative positions are unknown. Only numbers and the
system label leave this mode. Times reflect PC acquisition, not HDMI timing.
#>
[CmdletBinding(DefaultParameterSetName='Still')]
param(
    [Parameter(ParameterSetName='Still')][switch]$AsBase64,
    [Parameter(ParameterSetName='Still')][switch]$WideMenu,
    [Parameter(ParameterSetName='Still')][ValidateRange(0,8)][int]$LeftMarginPercent = 0,
    [Parameter(Mandatory, ParameterSetName='Timing')]
    [ValidateRange(3,240)][int]$MeasureSplashSeconds,
    [Parameter(Mandatory, ParameterSetName='Motion')]
    [ValidateRange(3,20)][int]$MeasureMotionSeconds,
    [Parameter(Mandatory, ParameterSetName='Motion')]
    [ValidateSet('GB','GBC','NES','SNES')][string]$MotionSystem
)

$ErrorActionPreference = 'Stop'
if ($MeasureSplashSeconds -and -not ('RetroNSQ.SplashMeter' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot 'SplashMeter.cs')
}
if ($MeasureMotionSeconds -and -not ('RetroNSQ.MotionMeter' -as [type])) {
    Add-Type -Path (Join-Path $PSScriptRoot 'MotionMeter.cs')
}
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Capture.MediaCapture, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Devices.Enumeration.DeviceInformation, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$null = [Windows.Devices.Enumeration.DeviceClass, Windows.Devices.Enumeration, ContentType=WindowsRuntime]
$asyncMethods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$asyncOp = $asyncMethods | Where-Object { $_.IsGenericMethodDefinition -and $_.GetGenericArguments().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*' } | Select-Object -First 1
$asyncAction = $asyncMethods | Where-Object { -not $_.IsGenericMethod -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
function Get-CameraResult($op, [Type]$type) {
    $task = $asyncOp.MakeGenericMethod($type).Invoke($null, @($op))
    if (-not $task.Wait(10000)) { throw 'Camera request timed out' }
    return $task.GetAwaiter().GetResult()
}
function Wait-CameraAction($op) {
    $task = $asyncAction.Invoke($null, @($op))
    if (-not $task.Wait(10000)) { throw 'Camera action timed out' }
    [void]$task.GetAwaiter().GetResult()
}
$inputs = Get-CameraResult ([Windows.Devices.Enumeration.DeviceInformation]::FindAllAsync([Windows.Devices.Enumeration.DeviceClass]::VideoCapture)) ([Windows.Devices.Enumeration.DeviceInformationCollection, Windows.Devices.Enumeration, ContentType=WindowsRuntime])
$brio = @($inputs | Where-Object { $_.Name -eq 'Logitech BRIO' -and $_.Id -match 'VID_046D&PID_085E' })
if ($brio.Count -ne 1) { throw 'No unique Logitech BRIO video source.' }
$null = [Windows.Media.Capture.MediaCaptureInitializationSettings, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Media.Capture.Frames.MediaFrameReader, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Media.Capture.Frames.MediaFrameReaderStartStatus, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Capture.MediaCaptureSharingMode, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Media.Capture.StreamingCaptureMode, Windows.Media.Capture, ContentType=WindowsRuntime]
$null = [Windows.Media.Capture.MediaCaptureMemoryPreference, Windows.Media.Capture, ContentType=WindowsRuntime]
$settings = [Windows.Media.Capture.MediaCaptureInitializationSettings]::new()
$settings.VideoDeviceId = $brio[0].Id
$settings.SharingMode = [Windows.Media.Capture.MediaCaptureSharingMode]::SharedReadOnly
$settings.StreamingCaptureMode = [Windows.Media.Capture.StreamingCaptureMode]::Video
$settings.MemoryPreference = [Windows.Media.Capture.MediaCaptureMemoryPreference]::Cpu
$cam = [Windows.Media.Capture.MediaCapture]::new()
$reader = $null
$frame = $null
$bmp = $null
$started = $false
try {
    Wait-CameraAction ($cam.InitializeAsync($settings))
    $sources = @($cam.FrameSources | ForEach-Object { $_.Value } | Where-Object { $_.Info.SourceKind.ToString() -eq 'Color' })
    if (-not $sources.Count) { throw 'No matching color stream.' }
    $source = $sources[0]
    $reader = Get-CameraResult ($cam.CreateFrameReaderAsync($source, 'BGRA8')) ([Windows.Media.Capture.Frames.MediaFrameReader])
    $status = Get-CameraResult ($reader.StartAsync()) ([Windows.Media.Capture.Frames.MediaFrameReaderStartStatus])
    if ($status.ToString() -ne 'Success') { throw ('Camera busy: ' + $status.ToString()) }
    $started = $true
    if ($MeasureSplashSeconds -or $MeasureMotionSeconds) {
        $duration = $MeasureSplashSeconds
        $delay = 120
        if ($MeasureMotionSeconds) {
            $duration = $MeasureMotionSeconds
            $delay = 12
            $systemName = $MotionSystem.ToUpperInvariant()
            $times = [Collections.Generic.List[int]]::new()
            $positions = [Collections.Generic.List[double]]::new()
            $detected = 0
        }
        else { $timer = [RetroNSQ.SplashMeter]::new() }
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $buf = $null
        $announced = $false
        while ($clock.Elapsed.TotalSeconds -lt $duration) {
            Start-Sleep -Milliseconds $delay
            $frame = $reader.TryAcquireLatestFrame()
            if (-not $frame) { continue }
            try {
                $acquired = $clock.ElapsedMilliseconds
                $bmp = $frame.VideoMediaFrame.SoftwareBitmap
                if (-not $bmp) { continue }
                $w = $bmp.PixelWidth
                $h = $bmp.PixelHeight
                if ($MeasureMotionSeconds -and ($w -ne 1920 -or $h -ne 1080)) {
                    throw 'Motion requires the calibrated 1920 by 1080 BRIO view.'
                }
                if (-not $buf -or $pixels.Length -ne 4*$w*$h) {
                    $pixels = [byte[]]::new(4*$w*$h)
                    $buf = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
                }
                $bmp.CopyToBuffer($buf)
                if ($MeasureMotionSeconds) {
                    $tick = [RetroNSQ.MotionMeter]::Locate($pixels, $w, $h, $systemName, $false)
                    $times.Add([int]$acquired)
                    $positions.Add($tick)
                    if ($tick -ge 0) { $detected++ }
                    continue
                }
                if ($timer.Observe($clock.Elapsed.TotalSeconds, $pixels, $w, $h)) {
                    return [pscustomobject]@{
                        VisibleSeconds = [Math]::Round($timer.Span, 2)
                        MatchingFrames = $timer.Hits
                        MaxSampleGapSeconds = [Math]::Round($timer.MaxGap, 3)
                    }
                }
                if ($timer.Ready -and -not $announced) {
                    Write-Host 'Logitech BRIO ready. Power on the SQ now.'
                    $announced = $true
                }
            }
            finally {
                if ($bmp) { $bmp.Dispose(); $bmp = $null }
                $frame.Dispose()
                $frame = $null
            }
        }
        if ($MeasureMotionSeconds) {
            if ($detected -lt 5 -or $detected * 2 -lt $times.Count) {
                throw 'No reliable Motion trace. Confirm the game, camera alignment and rail.'
            }
            return [pscustomobject]@{
                System = $systemName
                Detected = $detected
                AcquiredMs = $times.ToArray()
                Positions = $positions.ToArray()
            }
        }
        throw 'No complete SQ Unleashed interval. Check the monitor framing and start before power-on.'
    }
    Start-Sleep -Milliseconds 1100
    for ($i = 0; $i -lt 16; $i++) {
        $frame = $reader.TryAcquireLatestFrame()
        if ($frame) { break }
        Start-Sleep -Milliseconds 150
    }
    if (-not $frame -or -not $frame.VideoMediaFrame.SoftwareBitmap) { throw 'No shared video frame available.' }
    $bmp = $frame.VideoMediaFrame.SoftwareBitmap
    $w = $bmp.PixelWidth
    $h = $bmp.PixelHeight
    $pixels = [byte[]]::new(4 * $w * $h)
    $buf = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
    $bmp.CopyToBuffer($buf)
}
finally {
    if ($bmp) { $bmp.Dispose() }
    if ($frame) { $frame.Dispose() }
    try {
        if ($reader -and $started) { Wait-CameraAction ($reader.StopAsync()) }
    }
    finally {
        if ($reader) { $reader.Dispose() }
        if ($cam) { $cam.Dispose() }
    }
}

# Coordinates relative to the camera image. Keep the capture limited to
# the menu in the current bench layout. Recheck framing if the camera moves.
Add-Type -AssemblyName System.Drawing
$bitmap = [Drawing.Bitmap]::new($w, $h, [Drawing.Imaging.PixelFormat]::Format32bppRgb)
$menu = $null
try {
    $area = [Drawing.Rectangle]::new(0, 0, $w, $h)
    $bits = $bitmap.LockBits($area, [Drawing.Imaging.ImageLockMode]::WriteOnly, $bitmap.PixelFormat)
    try {
        [System.Runtime.InteropServices.Marshal]::Copy($pixels, 0, $bits.Scan0, $pixels.Length)
    }
    finally {
        $bitmap.UnlockBits($bits)
    }
    # In shared mode the BRIO can return its tighter 4:3 field of view.
    if ($w * 3 -eq $h * 4) {
        $crop = [Drawing.Rectangle]::new([int]($w * 0.17), [int]($h * 0.025), [int]($w * 0.60), [int]($h * 0.79))
    }
    elseif ($WideMenu -and $w * 9 -eq $h * 16) {
        # The SQ 02 main menu fills more of the BRIO frame than the stock UI.
        $crop = [Drawing.Rectangle]::new([int]($w * 0.193), [int]($h * 0.07), [int]($w * 0.596), [int]($h * 0.826))
    }
    else {
        $crop = [Drawing.Rectangle]::new([int]($w * 0.26), [int]($h * 0.025), [int]($w * 0.466), [int]($h * 0.79))
    }
    if ($LeftMarginPercent) {
        # Keep the score and the last character of the pairing code in view.
        $extra = [Math]::Min($crop.X, [int]($w * $LeftMarginPercent / 100))
        $crop = [Drawing.Rectangle]::new($crop.X - $extra, $crop.Y, $crop.Width + $extra, $crop.Height)
    }
    $menu = $bitmap.Clone($crop, $bitmap.PixelFormat)
    if ($AsBase64) {
        $stream = [IO.MemoryStream]::new()
        try {
            $menu.Save($stream, [Drawing.Imaging.ImageFormat]::Jpeg)
            [Convert]::ToBase64String($stream.ToArray())
        }
        finally {
            $stream.Dispose()
        }
    }
    else {
        Add-Type -AssemblyName System.Windows.Forms
        $dialog = [Windows.Forms.Form]::new()
        try {
            $dialog.Text = 'RetroN SQ - single frame'
            $dialog.BackgroundImage = $menu
            $dialog.BackgroundImageLayout = [Windows.Forms.ImageLayout]::Zoom
            $dialog.ClientSize = [Drawing.Size]::new([Math]::Min(780, $crop.Width), [Math]::Min(780, $crop.Height))
            $dialog.StartPosition = [Windows.Forms.FormStartPosition]::CenterScreen
            [void]$dialog.ShowDialog()
        }
        finally {
            $dialog.Dispose()
        }
    }
}
finally {
    if ($menu) { $menu.Dispose() }
    $bitmap.Dispose()
}
