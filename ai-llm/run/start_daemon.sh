#!/usr/bin/env bash
# An experiment-only Docker daemon. Does not edit /etc/docker/daemon.json.
set -euo pipefail
BASE=/var/lib/gvisor-ai-llm
SOCKET=unix:///var/run/ai-llm-docker.sock
mkdir -p "$BASE/logs"
if /usr/bin/docker -H "$SOCKET" info >/dev/null 2>&1; then
  echo 'Experiment Docker daemon already running.'
  exit 0
fi
python3 - "$BASE" <<'PY'
import json
import pathlib
import sys
base = pathlib.Path(sys.argv[1])
config = {
    "hosts": ["unix:///var/run/ai-llm-docker.sock"],
    "data-root": str(base / "docker"),
    "exec-root": str(base / "exec"),
    "pidfile": str(base / "dockerd.pid"),
    "bridge": "ai-llm0",
    "default-address-pools": [{"base": "172.29.0.0/16", "size": 24}],
    "runtimes": {
        "runsc": {"path": str(base / "bin/runsc"), "runtimeArgs": ["--platform=systrap"]},
        "runsc-kvm": {"path": str(base / "bin/runsc"), "runtimeArgs": ["--platform=kvm"]},
        "runsc-debug": {"path": str(base / "bin/runsc"), "runtimeArgs": [
            "--platform=systrap", "--debug", "--debug-log=" + str(base / "logs") + "/"]}
    }
}
(base / "daemon.json").write_text(json.dumps(config, indent=2))
PY
if ! ip link show ai-llm0 >/dev/null 2>&1; then
  ip link add name ai-llm0 type bridge
  ip addr add 172.30.117.1/24 dev ai-llm0
  ip link set ai-llm0 up
fi
ip -4 addr show dev ai-llm0 | grep -q '172.30.117.1/24' || {
  echo 'Existing ai-llm0 has an unexpected address; refusing to change it.' >&2
  exit 1
}
nohup /usr/bin/dockerd --config-file "$BASE/daemon.json" >"$BASE/logs/dockerd.log" 2>&1 < /dev/null &
for attempt in $(seq 1 30); do
  if /usr/bin/docker -H "$SOCKET" info >/dev/null 2>&1; then
    /usr/bin/docker -H "$SOCKET" info --format '{{range $name, $runtime := .Runtimes}}{{$name}} {{end}}'
    exit 0
  fi
  sleep 1
done
tail -50 "$BASE/logs/dockerd.log"
exit 1
