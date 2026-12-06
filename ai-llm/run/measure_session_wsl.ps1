# Reuses the prebuilt round-one image. Temporarily restarts WSL in offline mode.
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._-]*$')][string]$Name,
    [ValidateSet(6,12)][int]$Blocks = 6,
    [ValidateSet('session_reuse','idle_tradeoff','concurrent_sessions','idle_timeout_policy','stateful_agent')][string]$Experiment = 'session_reuse',
    [string]$Distro = 'Ubuntu'
)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$root = Split-Path $PSScriptRoot -Parent
$linuxRoot = '/mnt/' + $root.Substring(0,1).ToLower() + $root.Substring(2).Replace('\','/')
$linuxOutput = "/var/lib/gvisor-ai-llm/results/$Name"
$resultRoot = Join-Path $root 'results'
if (Test-Path -LiteralPath (Join-Path $resultRoot $Name)) { throw "Result directory already exists: $Name" }

$configPath = Join-Path $env:USERPROFILE '.wslconfig'
$temporaryConfig = "[wsl2]`r`nnetworkingMode=none`r`n"
$configStream = [IO.File]::Open($configPath, [IO.FileMode]::CreateNew)
try {
    try {
        $bytes = [Text.Encoding]::ASCII.GetBytes($temporaryConfig)
        $configStream.Write($bytes, 0, $bytes.Length)
    }
    finally { $configStream.Dispose() }
    & wsl.exe --shutdown
    if ($LASTEXITCODE -ne 0) { throw 'Could not shut down WSL.' }
    Start-Sleep -Seconds 9
    & wsl.exe -d $Distro -u root -- bash "$linuxRoot/run/start_session_daemon.sh"
    if ($LASTEXITCODE -ne 0) { throw 'Experiment Docker daemon did not start.' }
    & wsl.exe -d $Distro -u root -- test ! -e $linuxOutput
    if ($LASTEXITCODE -ne 0) { throw "Linux result directory already exists: $linuxOutput" }
    & wsl.exe -d $Distro -u root -- python3 -u "$linuxRoot/run/$Experiment.py" --out $linuxOutput --blocks $Blocks
    $experimentExit = $LASTEXITCODE
    New-Item -ItemType Directory -Force -Path $resultRoot | Out-Null
    & wsl.exe -d $Distro -u root -- cp -r $linuxOutput "$linuxRoot/results/"
    if ($LASTEXITCODE -ne 0) { throw 'Could not copy experiment artifacts.' }
    if ($experimentExit -ne 0) { throw "Experiment failed with exit $experimentExit. Partial evidence: $Name" }
}
finally {
    if ((Test-Path -LiteralPath $configPath) -and
        [IO.File]::ReadAllText($configPath) -eq $temporaryConfig) {
        Remove-Item -LiteralPath $configPath
        & wsl.exe --shutdown
        if ($LASTEXITCODE -ne 0) { throw 'Original configuration restored. WSL restart is still pending.' }
        Start-Sleep -Seconds 9
    }
    elseif (Test-Path -LiteralPath $configPath) {
        Write-Warning '.wslconfig changed during measurement; preserved it for review.'
    }
}
