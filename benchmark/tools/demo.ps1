<#
.SYNOPSIS
Run one scene of the live demo (demo/demo.py) inside the benchmark distro.

.DESCRIPTION
The demo needs measurement mode. Before recording:
    .\benchmark\tools\wsl-net.ps1 none
and afterwards:
    .\benchmark\tools\wsl-net.ps1 mirrored
This script does not switch modes itself: the switch restarts WSL and takes a while,
so it should not be part of the recording.

.EXAMPLE
.\benchmark\tools\demo.ps1 compare
The four runtimes: pure compute, one system call, opening a file on the host.

.EXAMPLE
.\benchmark\tools\demo.ps1 switches
gVisor with syscall patching or directfs switched off.

.EXAMPLE
.\benchmark\tools\demo.ps1 compare -Record
Also saves the output with its timing as benchmark\demo\recordings\compare.cast.
demo/render.py turns that file into a video.
#>
param(
    [Parameter(Mandatory)][ValidateSet('compare', 'switches')][string]$Scene,
    [string]$Distro = 'vt-gvisor',
    [switch]$Record
)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$bench = Split-Path $PSScriptRoot -Parent
# C:\a\b -> /mnt/c/a/b
$linuxBench = '/mnt/' + $bench.Substring(0, 1).ToLower() + $bench.Substring(2).Replace('\', '/')
if ($Record) {
    New-Item -ItemType Directory -Force (Join-Path $bench 'demo\recordings') | Out-Null
    wsl.exe -d $Distro -u root -- python3 -u "$linuxBench/demo/record.py" "$linuxBench/demo/recordings/$Scene.cast" `
        -- python3 -u "$linuxBench/demo/demo.py" $Scene
} else {
    wsl.exe -d $Distro -u root -- python3 -u "$linuxBench/demo/demo.py" $Scene
}
