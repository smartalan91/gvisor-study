#!/usr/bin/env bash
# bpftrace, for counting the system calls that reach the host kernel
# (run/host_syscalls.py). Needs network access, so run it before switching WSL
# to the measurement mode. Run as root.
set -euo pipefail

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends bpftrace

bpftrace --version
echo "system call tracepoints: $(ls /sys/kernel/tracing/events/syscalls | grep -c '^sys_enter_')"
