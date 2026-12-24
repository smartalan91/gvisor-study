#!/bin/bash
# Find which layer blocks io_uring: Docker's seccomp profile or gVisor itself.
# Run as root on a machine with Docker, runsc and gcc. Adds a second runtime,
# "runsc-iouring", which is the same runsc binary with --iouring.
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
gcc -static -Wall -Werror -o "$work/io_uring_test" io_uring_test.c

if ! docker info --format '{{range $k, $v := .Runtimes}}{{$k}} {{end}}' | grep -qw runsc-iouring; then
    runsc install --runtime=runsc-iouring -- --iouring >/dev/null 2>&1
    systemctl restart docker
fi

echo "host kernel $(uname -r), $(runsc --version | head -n1), $(runc --version | head -n1)"
echo
echo "== host"
"$work/io_uring_test"
for rt in runc runsc runsc-iouring; do
    for profile in default unconfined; do
        opts=()
        [ "$profile" = unconfined ] && opts=(--security-opt seccomp=unconfined)
        echo
        echo "== $rt, docker seccomp $profile"
        docker run --rm --network=none --runtime="$rt" "${opts[@]}" \
            -v "$work/io_uring_test:/t:ro" ubuntu:24.04 /t || echo "exit $?"
    done
done
