#!/bin/bash
# Count, from the host kernel's side, the splice() and uname() system calls
# that reach it while the same program runs on the host, in runc, and in runsc.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

command -v bpftrace >/dev/null || sudo apt-get install -y bpftrace
gcc -static -O2 -Wall -o splice-test splice-test.c
printf 'FROM ubuntu:24.04\nCOPY splice-test /splice-test\nENTRYPOINT ["/splice-test"]\n' > Dockerfile
sudo docker build -q -t splice-test . >/dev/null

PROG='tracepoint:syscalls:sys_enter_splice,
      tracepoint:syscalls:sys_enter_newuname
      { @[probe, comm] = count(); }'

run() {
    local name="$1"; shift
    echo "===== $name ====="
    sudo bpftrace -q -e "$PROG" -c "$*" 2>&1 | tee "trace-$name.txt"
    echo
}

run host  "$DIR/splice-test"
run runc  /usr/bin/docker run --rm --runtime=runc  splice-test
run runsc /usr/bin/docker run --rm --runtime=runsc splice-test

echo "===== summary: calls from the splice-test program seen by the host kernel ====="
for n in host runc runsc; do
    s=$(grep -E 'sys_enter_splice, splice-test' "trace-$n.txt" | grep -oE '[0-9]+$' || true)
    u=$(grep -E 'sys_enter_newuname, splice-test' "trace-$n.txt" | grep -oE '[0-9]+$' || true)
    printf '%-6s splice: %-5s uname: %s\n' "$n" "${s:-0}" "${u:-0}"
done
