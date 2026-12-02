#!/usr/bin/env bash
# Install Docker Engine and gVisor (runsc) on Ubuntu 24.04, then register two
# gVisor runtimes with Docker: runsc (systrap, the default platform) and
# runsc-kvm (KVM platform). Run as root. Safe to re-run.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

arch=$(dpkg --print-architecture)
codename=$(. /etc/os-release && echo "$VERSION_CODENAME")

apt-get update -qq
apt-get install -y -qq ca-certificates curl gnupg >/dev/null

# Docker's apt repository
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$arch signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
    > /etc/apt/sources.list.d/docker.list

# gVisor's apt repository (release channel)
curl -fsSL https://gvisor.dev/archive.key | gpg --dearmor --yes -o /usr/share/keyrings/gvisor-archive-keyring.gpg
echo "deb [arch=$arch signed-by=/usr/share/keyrings/gvisor-archive-keyring.gpg] https://storage.googleapis.com/gvisor/releases release main" \
    > /etc/apt/sources.list.d/gvisor.list

apt-get update -qq
apt-get install -y -qq docker-ce docker-ce-cli containerd.io runsc >/dev/null

# Register the runtimes in /etc/docker/daemon.json
runsc install
runsc install --runtime runsc-kvm -- --platform=kvm

systemctl enable -q docker
systemctl restart docker

echo "--- versions"
docker --version
runsc --version | head -n 1
echo "--- runtimes registered with Docker"
docker info --format '{{range $name, $_ := .Runtimes}}{{$name}} {{end}}'
