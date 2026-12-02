# Benchmark image: the same image runs under every runtime being compared.
FROM debian:bookworm-slim AS build
RUN apt-get update \
 && apt-get install -y --no-install-recommends gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*
COPY src/ /src/
# Static binaries, so they do not depend on anything else in the image.
RUN mkdir /out \
 && for name in syscall_bench mmap_bench files_bench cpu_bench; do \
        gcc -O2 -static -Wall -o /out/$name /src/$name.c || exit 1; \
    done

FROM debian:bookworm-slim
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        fio iperf3 nginx-light wrk procps \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build /out/ /usr/local/bin/
COPY nginx.conf /etc/vtbench/nginx.conf
# Files the benchmarks read: a small file on the image's root file system and
# two static files for nginx to serve.
RUN mkdir -p /opt/vtbench/scratch /srv/www \
 && head -c 4096 /dev/urandom > /opt/vtbench/testfile \
 && head -c 1024 /dev/urandom > /srv/www/1k.bin \
 && head -c 102400 /dev/urandom > /srv/www/100k.bin \
 && chmod -R a+rX /srv/www /opt/vtbench
