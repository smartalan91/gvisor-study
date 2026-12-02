/*
 * Cost of a trivial system call.
 *
 * getppid does almost no work in the kernel, so the time per call is the cost
 * of entering and leaving whatever handles system calls for this container:
 * the host kernel (runc), gVisor's Sentry, or a guest kernel (Kata).
 *
 * Two ways of making the same call are measured:
 *
 *   wrapper   getppid(), the libc wrapper. It compiles to the instruction pair
 *             "mov $110,%eax; syscall", which is how nearly every system call
 *             in a real program is made.
 *   indirect  syscall(SYS_getppid). The number arrives in a register, so the
 *             instructions before "syscall" are different.
 *
 * The difference matters for gVisor's systrap platform, which speeds up system
 * calls by rewriting the first instruction pattern in place.
 *
 * usage: syscall_bench [seconds]
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static void report(const char *name, long calls, double elapsed)
{
    printf("{\"bench\":\"%s\",\"calls\":%ld,\"seconds\":%.6f,\"ns_per_call\":%.1f}\n",
           name, calls, elapsed, elapsed / calls * 1e9);
}

int main(int argc, char **argv)
{
    double duration = argc > 1 ? atof(argv[1]) : 2.0;
    const long batch = 1000;
    long calls;
    double start, t;

    calls = 0;
    start = now();
    do {
        for (long i = 0; i < batch; i++)
            getppid();
        calls += batch;
        t = now();
    } while (t - start < duration);
    report("syscall_getppid", calls, t - start);

    calls = 0;
    start = now();
    do {
        for (long i = 0; i < batch; i++)
            syscall(SYS_getppid);
        calls += batch;
        t = now();
    } while (t - start < duration);
    report("syscall_getppid_indirect", calls, t - start);
    return 0;
}
