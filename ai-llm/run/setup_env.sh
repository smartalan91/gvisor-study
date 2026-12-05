#!/usr/bin/env bash
# Run explicitly as root in the intended experiment Linux environment.
set -euo pipefail
BASE=/var/lib/gvisor-ai-llm
mkdir -p "$BASE/bin" "$BASE/downloads"
if ! test -x /usr/bin/dockerd; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io ca-certificates curl bzip2
fi
VERSION=20261130.0
ARCH=$(uname -m)
URL="https://storage.googleapis.com/gvisor/releases/release/$VERSION/$ARCH"
cd "$BASE/downloads"
if ! test -x "$BASE/bin/runsc"; then
  curl --fail --location --retry 2 --max-time 180 -o gvisor.tar.bz2 "$URL/gvisor.tar.bz2"
  curl --fail --location --retry 2 --max-time 60 -o gvisor.tar.bz2.sha512 "$URL/gvisor.tar.bz2.sha512"
  sha512sum -c gvisor.tar.bz2.sha512
  tar -xjf gvisor.tar.bz2 -C "$BASE/bin"
fi
chmod -R a+rX "$BASE/bin"
"$BASE/bin/runsc" --version
/usr/bin/dockerd --version
test ! -e /dev/kvm || ls -l /dev/kvm
