mkdir -p ~/gvisor-lab/host_trace && cd ~/gvisor-lab/host_trace
cat > splice-test.c <<'CEOF'
// A normal program, not an exploit: move file data into a pipe with splice(),
// then ask the kernel for its version with uname().
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/utsname.h>
#include <unistd.h>

#define ROUNDS 100

int main(void) {
    const char *msg = "hello from splice test\n";
    size_t len = strlen(msg);
    int fd = open("/tmp/src.txt", O_CREAT | O_TRUNC | O_RDWR, 0644);
    if (fd < 0 || write(fd, msg, len) != (ssize_t)len) { perror("prepare"); return 1; }

    int ok = 0;
    for (int i = 0; i < ROUNDS; i++) {
        int p[2];
        char buf[64] = {0};
        if (pipe(p) < 0) { perror("pipe"); return 1; }
        lseek(fd, 0, SEEK_SET);
        if (splice(fd, NULL, p[1], NULL, len, 0) == (ssize_t)len &&
            read(p[0], buf, sizeof buf - 1) == (ssize_t)len && strcmp(buf, msg) == 0)
            ok++;
        close(p[0]);
        close(p[1]);
    }

    struct utsname u;
    uname(&u);
    printf("splice rounds succeeded: %d/%d\n", ok, ROUNDS);
    printf("uname release: %s\n", u.release);
    return ok == ROUNDS ? 0 : 1;
}
CEOF
cat > run_trace.sh <<'SEOF'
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
SEOF
chmod +x run_trace.sh && ./run_trace.sh
