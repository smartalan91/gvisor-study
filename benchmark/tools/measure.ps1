<#
.SYNOPSIS
Run one benchmark round from Windows, start to finish.

.DESCRIPTION
1. Switches WSL to networkingMode=none (restarts WSL; see README, "量測模式").
2. Runs run/bench.py inside the benchmark distro.
3. Copies the results to benchmark\results\<Name>.
4. Switches WSL back to mirrored, even if a step above failed.
5. Draws the figures with run/plot.py (needs Python with matplotlib on Windows).

Build the image first, while WSL still has network access:
    wsl -d vt-gvisor -u root -- bash <repo>/benchmark/run/build_image.sh

.EXAMPLE
.\benchmark\tools\measure.ps1 -Name 2026-12-05-round2
Full run, about 35 minutes.

.EXAMPLE
.\benchmark\tools\measure.ps1 -Name try -Quick
Short run, about 4 minutes. Checks that everything works; too short to quote numbers from.

.EXAMPLE
.\benchmark\tools\measure.ps1 -Name 2026-12-08-ablation -Runtimes runc,runsc,runsc-nopatch -NoPlot
Measure other registered runtimes, here gVisor with one feature switched off
(setup/04_ablation_runtimes.sh registers them). plot.py only knows the four standard
runtimes, so skip it and summarise with run/ablation.py instead.
#>
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9._-]+$')][string]$Name,
    [switch]$Quick,
    [string[]]$Runtimes,
    [switch]$NoPlot,
    [string]$Distro = 'vt-gvisor'
)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'

$bench = Split-Path $PSScriptRoot -Parent
$dest = Join-Path $bench "results\$Name"
if (Test-Path $dest) { throw "$dest already exists; pick another -Name." }

# C:\a\b -> /mnt/c/a/b
$linuxBench = '/mnt/' + $bench.Substring(0, 1).ToLower() + $bench.Substring(2).Replace('\', '/')
$linuxOut = "/var/lib/vtbench/results/$Name"
$benchArgs = @('python3', '-u', "$linuxBench/run/bench.py", '--out', $linuxOut)
if ($Quick) { $benchArgs += '--quick' }
if ($Runtimes) { $benchArgs += @('--runtimes', ($Runtimes -join ',')) }

$netTool = Join-Path $PSScriptRoot 'wsl-net.ps1'
$benchExit = 1
try {
    & $netTool none -Distro $Distro
    wsl.exe -d $Distro -u root -- @benchArgs
    $benchExit = $LASTEXITCODE
    if ($benchExit -eq 0) {
        wsl.exe -d $Distro -u root -- mkdir -p "$linuxBench/results"
        wsl.exe -d $Distro -u root -- cp -r $linuxOut "$linuxBench/results/"
    }
}
finally {
    & $netTool mirrored -Distro $Distro
}
if ($benchExit -ne 0) { throw "bench.py exited with code $benchExit; nothing was copied." }

if (-not $NoPlot) { python (Join-Path $bench 'run\plot.py') $dest }
"Results: $dest"
