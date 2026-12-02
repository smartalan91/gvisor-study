#!/usr/bin/env bash
# Install Kata Containers from the official static release (everything lands in
# /opt/kata) and register it with Docker as the "kata" runtime. Run as root.
# Safe to re-run. Override the version with KATA_VERSION=x.y.z.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

ver=${KATA_VERSION:-4.4.0}
tarball="kata-static-$ver-amd64.tar.zst"
url="https://github.com/kata-containers/kata-containers/releases/download/$ver/$tarball"
cache=/var/cache/kata-download

apt-get install -y -qq zstd python3 >/dev/null
if [ "$(cat /opt/kata/VERSION 2>/dev/null)" != "$ver" ]; then
    mkdir -p "$cache"
    if [ ! -f "$cache/$tarball" ]; then
        curl -fL --retry 3 -sS -o "$cache/$tarball.part" "$url"
        mv "$cache/$tarball.part" "$cache/$tarball"
    fi

    # The release is documented to unpack under /opt/kata only. Refuse anything else.
    if tar --zstd -tf "$cache/$tarball" | grep -v -E '^(\./)?(opt/?|opt/kata(/.*)?)?$' | grep -q .; then
        echo "error: $tarball contains paths outside /opt/kata" >&2
        exit 1
    fi
    tar --zstd -xf "$cache/$tarball" -C /
fi

# containerd looks up the shim binary by name on PATH. Kata 4.x ships the Rust
# runtime's shim under /opt/kata/runtime-rs/bin; older releases used /opt/kata/bin.
shim=$(find /opt/kata -type f -name containerd-shim-kata-v2 | head -n 1)
if [ -z "$shim" ]; then
    echo "error: containerd-shim-kata-v2 not found under /opt/kata" >&2
    exit 1
fi
ln -sf "$shim" /usr/local/bin/containerd-shim-kata-v2

# Add the runtime to /etc/docker/daemon.json without touching the other entries.
python3 - <<'EOF'
import json, pathlib
path = pathlib.Path("/etc/docker/daemon.json")
cfg = json.loads(path.read_text()) if path.exists() else {}
cfg.setdefault("runtimes", {})["kata"] = {"runtimeType": "io.containerd.kata.v2"}
path.write_text(json.dumps(cfg, indent=4) + "\n")
EOF
systemctl restart docker

echo "--- installed"
echo "Kata Containers $(cat /opt/kata/VERSION), shim at $shim"
echo "--- runtimes registered with Docker"
docker info --format '{{range $name, $_ := .Runtimes}}{{$name}} {{end}}'
