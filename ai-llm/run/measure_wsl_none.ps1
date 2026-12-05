# Run only after the user approves the temporary WSL restart/network change.
# This version deliberately supports an initially absent .wslconfig only.
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9._-]+$')][string]$Name,
    [ValidateRange(1,1000)][int]$Repeats = 20,
    [string]$Distro = 'Ubuntu'
)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$configPath = Join-Path $env:USERPROFILE '.wslconfig'
if (Test-Path -LiteralPath $configPath) { throw 'Existing .wslconfig: refusing to overwrite it.' }
$temporaryConfig = "[wsl2]`r`nnetworkingMode=none`r`n"
$root = Split-Path $PSScriptRoot -Parent
$linuxRoot = '/mnt/' + $root.Substring(0,1).ToLower() + $root.Substring(2).Replace('\','/')
try {
    [IO.File]::WriteAllText($configPath, $temporaryConfig, [Text.Encoding]::ASCII)
    & wsl.exe --shutdown
    if ($LASTEXITCODE -ne 0) { throw 'Could not shut down WSL.' }
    Start-Sleep -Seconds 9
    $filters = & wsl.exe -d $Distro -u root -- grep Seccomp_filters /proc/self/status
    if ($LASTEXITCODE -ne 0 -or $filters -notmatch 'Seccomp_filters:\s+0') {
        throw "WSL still has inherited filters: $filters"
    }
    & wsl.exe -d $Distro -u root -- bash "$linuxRoot/run/start_daemon.sh"
    if ($LASTEXITCODE -ne 0) { throw 'Experiment daemon did not start.' }
    & (Join-Path $PSScriptRoot 'measure.ps1') -Name $Name -Repeats $Repeats -Distro $Distro `
        -Runtimes runc,runsc,runsc-kvm
}
finally {
    if ((Test-Path -LiteralPath $configPath) -and
        [IO.File]::ReadAllText($configPath) -eq $temporaryConfig) {
        Remove-Item -LiteralPath $configPath
        & wsl.exe --shutdown
        Start-Sleep -Seconds 9
        & wsl.exe -d $Distro -u root -- true
        if ($LASTEXITCODE -ne 0) { Write-Warning 'Original WSL config restored; Ubuntu restart failed.' }
    }
    elseif (Test-Path -LiteralPath $configPath) {
        Write-Warning '.wslconfig changed during measurement; preserved it for manual review.'
    }
}
