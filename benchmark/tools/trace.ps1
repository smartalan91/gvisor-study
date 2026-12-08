<#
.SYNOPSIS
Count the system calls each runtime sends to the host kernel, start to finish.

.DESCRIPTION
1. Switches WSL to networkingMode=none (restarts WSL; see README, "量測模式").
2. Runs run/host_syscalls.py inside the benchmark distro.
3. Copies the results to benchmark\results\<Name>.
4. Switches WSL back to mirrored, even if a step above failed.

Install bpftrace first, while WSL still has network access:
    wsl -d vt-gvisor -u root -- bash <repo>/benchmark/setup/05_tracing.sh

.EXAMPLE
.\benchmark\tools\trace.ps1 -Name 2026-12-08-host-syscalls
All four runtimes and all workloads, about 3 minutes.
#>
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9._-]+$')][string]$Name,
    [string[]]$Runtimes,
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
$traceArgs = @('python3', '-u', "$linuxBench/run/host_syscalls.py", '--out', $linuxOut)
if ($Runtimes) { $traceArgs += @('--runtimes', ($Runtimes -join ',')) }

$netTool = Join-Path $PSScriptRoot 'wsl-net.ps1'
$traceExit = 1
try {
    & $netTool none -Distro $Distro
    wsl.exe -d $Distro -u root -- @traceArgs
    $traceExit = $LASTEXITCODE
    if ($traceExit -eq 0) {
        wsl.exe -d $Distro -u root -- mkdir -p "$linuxBench/results"
        wsl.exe -d $Distro -u root -- cp -r $linuxOut "$linuxBench/results/"
    }
}
finally {
    & $netTool mirrored -Distro $Distro
}
if ($traceExit -ne 0) { throw "host_syscalls.py exited with code $traceExit; nothing was copied." }
"Results: $dest"
