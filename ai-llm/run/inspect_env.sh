#!/usr/bin/env bash
set -u
uname -a
cat /etc/os-release
for tool in docker dockerd containerd runc runsc python3 curl apt-get; do
  command -v "$tool" || true
done
grep -E 'Seccomp|NoNewPrivs' /proc/self/status
df -h /
if command -v docker >/dev/null; then docker info; fi
if command -v runsc >/dev/null; then runsc --version; fi
ps -eo comm | head -20
