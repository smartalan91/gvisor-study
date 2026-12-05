param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9._-]+$')][string]$Name,
    [ValidateRange(1,1000)][int]$Repeats = 20,
    [string[]]$Runtimes = @('runc', 'runsc'),
    [ValidateSet('all','preflight','performance','boundary')][string]$Only = 'all',
    [string]$Distro = 'Ubuntu'
)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
$root = Split-Path $PSScriptRoot -Parent
$linuxRoot = '/mnt/' + $root.Substring(0,1).ToLower() + $root.Substring(2).Replace('\','/')
$linuxOutput = "/var/lib/gvisor-ai-llm/results/$Name"
$destination = Join-Path $root "results\$Name"
if (Test-Path -LiteralPath $destination) { throw "Result directory already exists: $destination" }
$arguments = @('python3', '-u', "$linuxRoot/run/experiment.py", '--out', $linuxOutput,
               '--repeats', "$Repeats", '--only', $Only, '--runtimes') + $Runtimes
& wsl.exe -d $Distro -u root -- @arguments
$experimentExit = $LASTEXITCODE
# Preserve diagnostics even if runtime preflight or a later assertion fails.
New-Item -ItemType Directory -Force -Path (Join-Path $root 'results') | Out-Null
& wsl.exe -d $Distro -u root -- cp -r $linuxOutput "$linuxRoot/results/"
if ($LASTEXITCODE -ne 0) { throw 'Could not copy experiment artifacts.' }
if ($experimentExit -ne 0) { throw "Experiment exited with $experimentExit. Diagnostics: $destination" }
"Results: $destination"
