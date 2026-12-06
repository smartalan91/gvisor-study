#!/usr/bin/env bash
# Fetch pinned upstream CPU binaries and public model weights before WSL goes offline.
set -euo pipefail
base=/var/lib/gvisor-ai-llm/local-model
archive=llama-b12977-bin-ubuntu-x64.tar.gz
model=qwen2.5-0.5b-instruct-q4_k_m.gguf
mkdir -p "$base"
cd "$base"
fetch() {
    local url=$1 filename=$2 expected=$3
    if ! printf '%s  %s\n' "$expected" "$filename" | sha256sum -c --status; then
        curl --fail --location --retry 2 --max-time 300 -o "$filename.part" "$url"
        printf '%s  %s.part\n' "$expected" "$filename" | sha256sum -c
        mv -- "$filename.part" "$filename"
    fi
}
fetch "https://github.com/ggml-org/llama.cpp/releases/download/b12977/$archive" "$archive" \
    59087e9af2e630a53bc41949c297b69a34d8c2b5aa6b60e1aa1fe11804d0a76b
fetch "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/6dd44a1fb35d11b5d1b28902876ce3cc9e882d0e/$model" "$model" \
    74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db
tar -xzf "$archive"
find "$base" -name llama-completion -type f
