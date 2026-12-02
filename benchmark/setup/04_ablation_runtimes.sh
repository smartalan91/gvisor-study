#!/usr/bin/env bash
# Register extra gVisor runtimes with Docker, each with one feature switched off,
# to measure what that feature contributes. Run as root after 01_docker_gvisor.sh.
#
#   runsc-nopatch      systrap without rewriting "mov $nr,%eax; syscall" in place
#   runsc-nodirectfs   files reached through the Gofer process instead of directly
#   runsc-nooverlay    no in-memory overlay on top of the root file system
#   runsc-hostnet      the host kernel's network stack instead of netstack
set -euo pipefail

runsc install --runtime runsc-nopatch    -- --systrap-disable-syscall-patching
runsc install --runtime runsc-nodirectfs -- --directfs=false
runsc install --runtime runsc-nooverlay  -- --overlay2=none
runsc install --runtime runsc-hostnet    -- --network=host
systemctl restart docker

docker info --format '{{range $name, $_ := .Runtimes}}{{$name}} {{end}}'
