# Exercise run_build.ps1 with simulated CLI responses only. No build, Docker
# daemon, WSL distribution, network access or stock image is needed.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Windows PowerShell 5.1 exports Get-FileHash as a function. Load the
# utility module before defining the script-local replacement.
Import-Module Microsoft.PowerShell.Utility -ErrorAction Stop
$wrapper = Join-Path (Split-Path -Parent $PSScriptRoot) 'run_build.ps1'
$work = Join-Path ([IO.Path]::GetTempPath()) ("retron wrapper " + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $work) { throw 'Fixture directory already exists.' }

function Get-EmptyBuildProbe {
    [pscustomobject]@{
        Available = @(); Probes = @(); Docker = @(); Wsl = @()
        Stock = @(); Verify = @(); Fail = ''
    }
}

function python {
    if ($args[0] -ne '-I' -or $args[1] -ne '-B' -or
        (Split-Path -Leaf $args[2]) -ne 'release_image.py') { throw 'Unexpected Python invocation.' }
    switch ($args[3]) {
        'check-stock' { $probe.Stock += $args[4] }
        'verify' { $probe.Verify += $args[4] }
        default { throw 'Unexpected Python action.' }
    }
    Set-Variable -Name LASTEXITCODE -Scope 1 -Value ([int]($probe.Fail -eq $args[3]))
}

function git {
    if ($args[0] -ne '-C' -or $args[2] -ne 'rev-parse' -or $args[3] -ne 'HEAD:kernel') {
        throw 'Unexpected Git action.'
    }
    Set-Variable -Name LASTEXITCODE -Scope 1 -Value 0
    if ($probe.Fail -eq 'kernel') { return 'another-kernel' }
    '4d34316e3f41f55dfa26674e262ba7c5aa3900c6'
}

# The release inputs live outside version control. Only the three exact
# paths below are simulated. Keep output collision checks on the real disk.
$fixtureRoot = Split-Path -Parent $PSScriptRoot
$sourceArchive = Join-Path $fixtureRoot 'buildroot/dl/dropbear-2026.95.tar.bz2'
$libraryImage = Join-Path $fixtureRoot 'archive/known-good/retron-sq-cfw-v3.8.47-BOOTS.img'
$runtimeImage = Join-Path $fixtureRoot 'release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img'

function Test-Path([string]$LiteralPath, [string]$PathType = 'Any') {
    if ($LiteralPath -eq $sourceArchive) { return $probe.Fail -ne 'missing-server' }
    if ($LiteralPath -eq $libraryImage) { return $probe.Fail -ne 'missing-library' }
    if ($LiteralPath -eq $runtimeImage) { return $probe.Fail -ne 'missing-runtime' }
    Microsoft.PowerShell.Management\Test-Path -LiteralPath $LiteralPath -PathType $PathType
}

function Get-FileHash([string]$LiteralPath, [string]$Algorithm) {
    if ($LiteralPath -ne $sourceArchive -or $Algorithm -ne 'SHA256') { throw 'Unexpected source digest request.' }
    $hash = '931b8ed5e8f5493951af656bf0e52164e7cc49a073f8942fabb580472680ad36'
    if ($probe.Fail -eq 'wrong-server') { $hash = '0' * 64 }
    [pscustomobject]@{Hash=$hash}
}

function docker.exe {
    if ($args[0] -eq 'image' -and $args[1] -eq 'inspect') {
        $probe.Probes += $args[2]
        Set-Variable -Name LASTEXITCODE -Scope 1 -Value ([int]($args[2] -notin $probe.Available))
    } elseif ($args[0] -eq 'run') {
        $probe.Docker = $args
        Set-Variable -Name LASTEXITCODE -Scope 1 -Value ([int]($probe.Fail -eq 'run'))
    } else { throw 'Unexpected Docker command.' }
}

function wsl.exe {
    if ($args[0] -ne '-d' -or $args[1] -ne 'Ubuntu' -or $args[2] -ne '--exec') {
        throw 'Unexpected WSL command.'
    }
    if ($args[3] -eq '/usr/bin/wslpath') {
        '/mapped/' + (Split-Path -Leaf $args[6])
    } elseif ($args[3] -eq '/bin/bash') {
        $probe.Wsl = $args
    } else { throw 'Unexpected Ubuntu program.' }
    Set-Variable -Name LASTEXITCODE -Scope 1 -Value ([int]($probe.Fail -eq $args[3]))
}

$script:checks = 0
function Assert-Build([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
    $script:checks++
}

function Assert-BuildRejected([scriptblock]$Command, [string]$Match) {
    try { & $Command | Out-Null }
    catch {
        if ($_.Exception.Message -notmatch $Match) { throw }
        $script:checks++
        return
    }
    throw "Expected error matching $Match."
}

$originalPath = $env:PATH
try {
    $env:PATH = ''
    foreach ($name in 'python', 'docker.exe', 'wsl.exe') {
        if ((Get-Command $name).CommandType -ne 'Function') { throw "Missing test double for $name." }
    }
    $probe = Get-EmptyBuildProbe
    & $wrapper -OutputDirectory $work -CheckOnly | Out-Null
    Assert-Build ($probe.Stock.Count -eq 1 -and -not $probe.Probes -and -not $probe.Wsl) 'Check-only selected a backend.'
    Assert-Build (-not (Test-Path -LiteralPath $work)) 'Check-only created build output.'

    $probe = Get-EmptyBuildProbe
    $probe.Available = @('retron-sq-build:packaging', 'retron-sq-build')
    & $wrapper -OutputDirectory $work -StockRoot $PSScriptRoot -CoresDirectory $PSScriptRoot -UsbEthernet:$false | Out-Null
    Assert-Build ($probe.Docker -contains 'retron-sq-build') 'The reader module requires the ARM compiler.'
    Assert-Build ($probe.Docker -contains '--pull=never' -and $probe.Docker -contains 'none') 'Unexpected online packaging.'
    Assert-Build ($probe.Docker -contains "type=bind,source=$work,target=/release") 'Output path was split.'
    foreach ($mount in '/stock', '/cores') {
        Assert-Build ($probe.Docker -contains "type=bind,source=$PSScriptRoot,target=$mount,readonly") "Missing read-only mount $mount."
    }
    Assert-Build ($probe.Verify.Count -eq 1 -and (Split-Path $probe.Verify[0]) -eq $work) 'Missing host verification.'
    Assert-Build ($probe.Docker -notcontains '--usb-ethernet' -and $probe.Docker -contains '--no-usb-ethernet') 'Missing explicit opt-out.'

    $probe = Get-EmptyBuildProbe
    $probe.Available = @('retron-sq-build:packaging', 'retron-sq-build')
    & $wrapper -OutputDirectory $work | Out-Null
    Assert-Build ($probe.Docker -contains 'retron-sq-build' -and $probe.Docker -contains 'none' -and
                  $probe.Docker -contains '--usb-ethernet') 'Ethernet requires the offline ARM compiler.'
    Assert-Build ((Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Standard-11-Ethernet.img') 'Wrong Standard image revision.'
    $probe = Get-EmptyBuildProbe
    & $wrapper -OutputDirectory $work -UsbEthernet -Backend WSL | Out-Null
    Assert-Build ($probe.Wsl -contains '--usb-ethernet') 'WSL ignored the driver selection.'
    $probe = Get-EmptyBuildProbe
    $probe.Fail = 'kernel'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -CheckOnly } 'verified SQ Linux'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -CheckOnly -UsbEthernet:$false } 'verified SQ Linux'
    foreach ($failure in 'missing-server', 'wrong-server') {
        $probe = Get-EmptyBuildProbe
        $probe.Fail = $failure
        Assert-BuildRejected { & $wrapper -OutputDirectory $work -CheckOnly } 'Dropbear 2026\.95'
        Assert-Build (-not $probe.Docker -and -not $probe.Wsl) 'Launched with an unverified source.'
        & $wrapper -OutputDirectory $work -CheckOnly -UsbEthernet:$false | Out-Null
    }
    $probe.Fail = 'missing-library'
    Assert-BuildRejected { & $wrapper -CheckOnly -Edition Hardware } 'Missing hardware build input'
    $probe.Fail = 'missing-runtime'
    Assert-BuildRejected { & $wrapper -CheckOnly -Edition Universal } 'Missing pinned SQ 10 runtime'
    & $wrapper -CheckOnly -Edition Universal -FromSource | Out-Null
    $probe = Get-EmptyBuildProbe

    Assert-BuildRejected { & $wrapper -OutputDirectory $work -Edition Hardware -CoresDirectory $PSScriptRoot } 'own cores'
    & {
        $probe = Get-EmptyBuildProbe
        & $wrapper -OutputDirectory $work -Backend Docker -Edition Universal -FromSource | Out-Null
        Assert-Build ($probe.Docker -contains '--from-source' -and $probe.Docker -contains '--universal' -and
                      $probe.Docker -contains '--library-image' -and $probe.Docker -notcontains '--runtime-image') 'Source build reused the old runtime.'
        Assert-Build ((Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Universal-12-Ethernet.img') 'Source revision missing.'
        $probe = Get-EmptyBuildProbe
        & $wrapper -OutputDirectory $work -Backend WSL -Edition Hardware -FromSource -UsbEthernet | Out-Null
        Assert-Build ((Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Hardware-12-Ethernet.img') 'Source Ethernet filename mismatch.'
        $probe = Get-EmptyBuildProbe
        & $wrapper -OutputDirectory $work -Backend WSL -Edition Universal -FromSource -UsbEthernet:$false | Out-Null
        Assert-Build ($probe.Wsl -contains '--no-usb-ethernet' -and (Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Universal-12.img') 'WSL did not opt out.'
    }
    & {
        $probe = Get-EmptyBuildProbe
        $probe.Available = @('retron-sq-build:packaging', 'retron-sq-build')
        & $wrapper -OutputDirectory $work -Edition Universal | Out-Null
        Assert-Build ($probe.Docker -contains 'retron-sq-build' -and $probe.Docker -contains 'none' -and
                      $probe.Docker -contains '--runtime-image' -and $probe.Docker -contains '--library-image' -and
                      $probe.Docker -contains '--universal') 'Universal build inputs or compiler missing.'
        Assert-Build ((Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Universal-11-Ethernet.img') 'Wrong universal filename.'
        Assert-Build ($probe.Docker -contains '/workspace/release_output/sq-10/RetroN-SQ-Universal-10-Ethernet.img') 'Stale frontend input.'
        $probe = Get-EmptyBuildProbe
        & $wrapper -OutputDirectory $work -Backend WSL -Edition Hardware | Out-Null
        Assert-Build ($probe.Wsl -notcontains '--universal' -and $probe.Wsl -contains '--library-image' -and
                      $probe.Wsl -contains '--runtime-image') 'Hardware edition must not auto-expand.'
        Assert-Build ((Split-Path -Leaf $probe.Verify[0]) -ceq 'RetroN-SQ-Hardware-11-Ethernet.img') 'Wrong hardware filename.'
    }

    $probe = Get-EmptyBuildProbe
    $probe.Available = @('retron-sq-build')
    & $wrapper -OutputDirectory $work | Out-Null
    Assert-Build ($probe.Probes.Count -eq 1 -and $probe.Docker -contains 'retron-sq-build' -and
                  $probe.Docker -contains 'none') 'Full image fallback lost offline mode.'

    $probe = Get-EmptyBuildProbe
    & $wrapper -OutputDirectory $work | Out-Null
    Assert-Build ($probe.Probes.Count -eq 1 -and -not $probe.Docker -and $probe.Wsl -contains '/mapped/build_release_image-v2.sh') 'Missing WSL fallback.'
    Assert-Build ($probe.Wsl -contains ('/mapped/' + (Split-Path -Leaf $work))) 'WSL path with spaces was split.'

    $probe = Get-EmptyBuildProbe
    & $wrapper -OutputDirectory $work -Backend WSL -FromSource | Out-Null
    Assert-Build (-not $probe.Probes -and $probe.Wsl -contains '--from-source') 'Explicit WSL source build was redirected.'

    $probe = Get-EmptyBuildProbe
    $probe.Available = @('retron-sq-build')
    & $wrapper -OutputDirectory $work -FromSource | Out-Null
    Assert-Build ($probe.Probes.Count -eq 1 -and $probe.Docker -contains '--from-source' -and
                  $probe.Docker -notcontains '--network') 'Source build did not use the full SDK.'
    Assert-Build ($probe.Docker -contains 'type=volume,source=retron_sq_build_cache,target=/tmp/buildroot-build') 'Wrong default cache.'

    $probe = Get-EmptyBuildProbe
    & $wrapper -OutputDirectory $work -FromSource -SdkVolume 'fresh-1' | Out-Null
    Assert-Build ($probe.Docker -contains 'type=volume,source=fresh-1,target=/tmp/buildroot-build' -and
                  -not $probe.Wsl) 'Named cache was ignored.'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -SdkVolume 'fresh-1' } 'requires a Docker'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -Backend WSL -FromSource -SdkVolume 'fresh-1' } 'requires a Docker'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -FromSource -SdkVolume 'bad,option' } 'SdkVolume'
    Assert-BuildRejected { & $wrapper -OutputDirectory $work -FromSource -CoresDirectory $PSScriptRoot } 'own cores'

    foreach ($fault in 'check-stock', 'run', 'verify') {
        $probe = Get-EmptyBuildProbe
        $probe.Fail = $fault
        Assert-BuildRejected { & $wrapper -OutputDirectory $work -Backend Docker } 'failed'
        if ($fault -ne 'verify') { Assert-Build (-not $probe.Verify) 'Verified a failed build.' }
        if ($fault -eq 'check-stock') { Assert-Build (-not $probe.Docker) 'Built despite a stock input failure.' }
    }
    Write-Output "$script:checks build wrapper checks passed."
} finally {
    $env:PATH = $originalPath
    # Non-recursive. Preserve any unexpected files for investigation.
    if ([IO.Directory]::Exists($work)) { [IO.Directory]::Delete($work) }
}
