#!/usr/bin/env bash
# Run one container under each runtime and report the kernel it sees, the first
# lines of dmesg (gVisor prints its own boot log), and whether outbound network
# works. Usage: 02_smoke_test.sh [runtime ...]
set -u
runtimes=("$@")
[ ${#runtimes[@]} -eq 0 ] && runtimes=(runc runsc runsc-kvm)

for rt in "${runtimes[@]}"; do
    echo "=== $rt"
    timeout 120 docker run --rm --runtime="$rt" alpine sh -c '
        echo "kernel: $(uname -r)"
        dmesg 2>/dev/null | head -n 2
        wget -q -T 10 -O /dev/null http://example.com && echo "network: ok" || echo "network: FAIL"
    ' 2>&1
    echo "exit code: $?"
done
