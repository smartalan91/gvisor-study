/*
 * CPU-bound control workload: multiply two 512x512 matrices a fixed number of
 * times. It makes almost no system calls, so every runtime should finish in
 * about the same time. A large gap here would point at the measurement setup
 * rather than at the sandbox.
 *
 * usage: cpu_bench [repetitions]
 */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define N 512

static double now(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

int main(int argc, char **argv)
{
    int reps = argc > 1 ? atoi(argv[1]) : 20;
    double *a = malloc(sizeof(double) * N * N);
    double *b = malloc(sizeof(double) * N * N);
    double *c = malloc(sizeof(double) * N * N);
    if (!a || !b || !c) {
        perror("malloc");
        return 1;
    }
    for (int i = 0; i < N * N; i++) {
        a[i] = (i % 97) * 0.01;
        b[i] = (i % 89) * 0.02;
    }

    double start = now();
    double checksum = 0.0;
    for (int r = 0; r < reps; r++) {
        for (int i = 0; i < N * N; i++)
            c[i] = 0.0;
        for (int i = 0; i < N; i++)
            for (int k = 0; k < N; k++) {
                double aik = a[i * N + k];
                for (int j = 0; j < N; j++)
                    c[i * N + j] += aik * b[k * N + j];
            }
        checksum += c[(r * 7919) % (N * N)];
    }
    double elapsed = now() - start;

    printf("{\"bench\":\"cpu_matmul\",\"repetitions\":%d,\"seconds\":%.6f,\"checksum\":%.3f}\n",
           reps, elapsed, checksum);
    return 0;
}
