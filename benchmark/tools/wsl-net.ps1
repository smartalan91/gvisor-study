# Switch the WSL2 networking mode and restart WSL.
#
#   .\wsl-net.ps1 none       before measuring
#   .\wsl-net.ps1 mirrored   after measuring
#
# Why: in WSL's mirrored mode every process inherits a seccomp filter from PID 1.
# It keeps gVisor's systrap platform from starting and taxes every host system
# call. With networking set to "none" the filter is not installed.
#
# This edits %USERPROFILE%\.wslconfig and runs "wsl --shutdown", which stops
# every running WSL distro. In "none" mode WSL has no outbound network.
param(
    [Parameter(Mandatory)][ValidateSet('none', 'mirrored')][string]$Mode,
    [string]$Distro = 'vt-gvisor'
)
$ErrorActionPreference = 'Stop'

$cfg = Join-Path $env:USERPROFILE '.wslconfig'
$text = Get-Content $cfg -Raw
if ($text -notmatch '(?m)^networkingMode=') {
    throw "No networkingMode line in $cfg; add one under [wsl2] first."
}
$text = $text -replace '(?m)^networkingMode=[^\r\n]*', "networkingMode=$Mode"
Set-Content -Path $cfg -Value $text -NoNewline -Encoding ascii

wsl.exe --shutdown
Start-Sleep -Seconds 9   # WSL needs a few seconds to stop its VM before the new setting applies

$filters = wsl.exe -d $Distro -u root -- grep Seccomp_filters /proc/1/status
"networkingMode=$Mode; PID 1 in ${Distro}: $filters"
