#!/bin/bash
# Install Docker and a checksum-verified gVisor release inside the lab machine.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
REL=${REL:-20261123.2}
ARCH=$(uname -m)
URL="https://storage.googleapis.com/gvisor/releases/release/$REL/$ARCH"
dl=$(mktemp -d)

command -v curl >/dev/null && command -v zstd >/dev/null || {
    apt-get update -qq
    apt-get install -y -qq curl ca-certificates zstd bzip2 >/dev/null
}
(cd "$dl" && curl -fsSL --remote-name-all "$URL/gvisor.tar.zstd" "$URL/gvisor.tar.zstd.sha512") &
dl_pid=$!
command -v docker >/dev/null || apt-get install -y -qq docker.io python3 > /tmp/apt.log 2>&1 || { tail -20 /tmp/apt.log; exit 1; }
wait "$dl_pid"

(cd "$dl" && sha512sum -c gvisor.tar.zstd.sha512)
tar --zstd -tf "$dl/gvisor.tar.zstd" | head -20
tar --zstd --no-same-owner -xf "$dl/gvisor.tar.zstd" -C /usr/local/bin
rm -rf "$dl"
runsc install
systemctl restart docker
docker pull -q ubuntu:24.04
runsc --version | head -1
docker --version
docker info --format '{{range $k,$v := .Runtimes}}{{$k}} {{end}}'
for rt in runc runsc; do
    echo "== $rt"
    docker run --rm --runtime="$rt" ubuntu:24.04 uname -a || echo "FAILED: $rt"
done
