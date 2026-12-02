#!/usr/bin/env bash
# Build the benchmark image and make sure the tiny image used for the start-up
# test is present. Needs network access, so run it before switching WSL to the
# measurement mode. Run as root inside the benchmark environment.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)

docker build -q -t vt-bench:latest "$here/image"
docker image inspect alpine:latest >/dev/null 2>&1 || docker pull -q alpine:latest

# Directory that is bind-mounted into containers for the file benchmarks.
mkdir -p /var/lib/vtbench/vol
head -c 4096 /dev/urandom > /var/lib/vtbench/vol/testfile
chmod -R a+rwX /var/lib/vtbench/vol

docker images --format '{{.Repository}}:{{.Tag}}  {{.ID}}  {{.Size}}' | grep -E '^(vt-bench|alpine):'
