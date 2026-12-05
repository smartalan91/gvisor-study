#!/usr/bin/env bash
set -euo pipefail
base=/var/lib/gvisor-ai-llm
pidfile="$base/dockerd.pid"
if test -f "$pidfile" && ! /usr/bin/docker -H unix:///var/run/ai-llm-docker.sock info >/dev/null 2>&1; then
  pid=$(cat "$pidfile")
  if [[ "$pid" =~ ^[0-9]+$ ]] && test -r "/proc/$pid/cmdline" &&
    tr '\0' '\n' < "/proc/$pid/cmdline" | grep -Fxq "$base/daemon.json"; then
    echo "The experiment Docker process is running but its socket is unavailable." >&2
    exit 1
  fi
  stale=$(mktemp "$base/dockerd.stale.XXXXXX")
  mv -- "$pidfile" "$stale"
fi
exec bash "$(dirname -- "${BASH_SOURCE[0]}")/start_daemon.sh"
