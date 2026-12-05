#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export DOCKER_HOST=unix:///var/run/ai-llm-docker.sock
export DOCKER_BUILDKIT=0
/usr/bin/docker build --tag ai-llm-tools:20261206 "$ROOT/image"
/usr/bin/docker image inspect ai-llm-tools:20261206 --format '{{.Id}}'
