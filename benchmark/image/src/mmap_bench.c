/*
 * Cost of memory mapping.
 *
 *   map    mmap + munmap of 64 KiB without touching it: the cost of creating
 *          and destroying a mapping.
 *   touch  mmap 1 MiB, write one byte to every page, munmap: adds the cost of
 *          the page faults that actually back the mapping with memory.
 *
 * gVisor keeps its own address-space bookkeeping in the Sentry and mirrors it
 * to the host through the platform, so both paths are more expensive there.
 *
 * usage: mmap_bench map|touch [seconds]
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

int main(int argc, char **argv)
{
    if (argc < 2 || (strcmp(argv[1], "map") != 0 && strcmp(argv[1], "touch") != 0)) {
        fprintf(stderr, "usage: %s map|touch [seconds]\n", argv[0]);
        return 2;
    }
    int touch = strcmp(argv[1], "touch") == 0;
    double duration = argc > 2 ? atof(argv[2]) : 2.0;
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    size_t len = touch ? (1u << 20) : (64u << 10);
    const long batch = 10;
    long iterations = 0;
    double start = now(), t;

    do {
        for (long i = 0; i < batch; i++) {
            volatile char *p = mmap(NULL, len, PROT_READ | PROT_WRITE,
                                    MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) {
                perror("mmap");
                return 1;
            }
            if (touch)
                for (size_t off = 0; off < len; off += page)
                    p[off] = 1;
            munmap((void *)p, len);
        }
        iterations += batch;
        t = now();
    } while (t - start < duration);

    double elapsed = t - start;
    double ns_iter = elapsed / iterations * 1e9;
    if (touch)
        printf("{\"bench\":\"mmap_touch\",\"iterations\":%ld,\"seconds\":%.6f,"
               "\"ns_per_iteration\":%.1f,\"ns_per_page\":%.1f}\n",
               iterations, elapsed, ns_iter, ns_iter / (len / page));
    else
        printf("{\"bench\":\"mmap_map\",\"iterations\":%ld,\"seconds\":%.6f,"
               "\"ns_per_iteration\":%.1f}\n",
               iterations, elapsed, ns_iter);
    return 0;
}
