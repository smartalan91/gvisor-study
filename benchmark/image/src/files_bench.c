/*
 * Cost of file-system metadata operations.
 *
 *   openclose <file>     open an existing file read-only and close it.
 *   createunlink <dir>   create a file, write 4 KiB, close it, delete it.
 *
 * Run it against different locations to see which path a runtime takes:
 * the image's root file system, a directory bind-mounted from the host, and
 * a tmpfs. In gVisor a tmpfs lives entirely inside the Sentry, while host
 * files go through the Gofer or directfs.
 *
 * usage: files_bench openclose <file> <label> [seconds]
 *        files_bench createunlink <dir> <label> [seconds]
 */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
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
    if (argc < 4) {
        fprintf(stderr, "usage: %s openclose <file> <label> [seconds]\n"
                        "       %s createunlink <dir> <label> [seconds]\n", argv[0], argv[0]);
        return 2;
    }
    const char *mode = argv[1], *path = argv[2], *label = argv[3];
    double duration = argc > 4 ? atof(argv[4]) : 2.0;
    long ops = 0;
    double start, t;

    if (strcmp(mode, "openclose") == 0) {
        const long batch = 100;
        start = now();
        do {
            for (long i = 0; i < batch; i++) {
                int fd = open(path, O_RDONLY);
                if (fd < 0) {
                    perror(path);
                    return 1;
                }
                close(fd);
            }
            ops += batch;
            t = now();
        } while (t - start < duration);
    } else if (strcmp(mode, "createunlink") == 0) {
        const long batch = 20;
        char buf[4096], name[4096];
        memset(buf, 'x', sizeof buf);
        start = now();
        do {
            for (long i = 0; i < batch; i++) {
                snprintf(name, sizeof name, "%s/vtb_%d_%ld", path, (int)getpid(), i);
                int fd = open(name, O_CREAT | O_WRONLY | O_TRUNC, 0644);
                if (fd < 0) {
                    perror(name);
                    return 1;
                }
                if (write(fd, buf, sizeof buf) != (ssize_t)sizeof buf) {
                    perror("write");
                    return 1;
                }
                close(fd);
                unlink(name);
            }
            ops += batch;
            t = now();
        } while (t - start < duration);
    } else {
        fprintf(stderr, "unknown mode: %s\n", mode);
        return 2;
    }

    double elapsed = t - start;
    printf("{\"bench\":\"files_%s_%s\",\"ops\":%ld,\"seconds\":%.6f,\"ns_per_op\":%.1f}\n",
           mode, label, ops, elapsed, elapsed / ops * 1e9);
    return 0;
}
