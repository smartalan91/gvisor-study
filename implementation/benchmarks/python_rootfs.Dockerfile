FROM ubuntu:24.04

ARG GVISOR_RELEASE=20261130.0
RUN apt-get update \
    && apt-get install -y --no-install-recommends bzip2 ca-certificates curl erofs-utils python3 \
    && rm -rf /var/lib/apt/lists/* \
    && release_url="https://storage.googleapis.com/gvisor/releases/release/${GVISOR_RELEASE}/$(uname -m)" \
    && cd /tmp \
    && curl -fsSLO "${release_url}/gvisor.tar.bz2" \
    && curl -fsSLO "${release_url}/gvisor.tar.bz2.sha512" \
    && sha512sum -c gvisor.tar.bz2.sha512 \
    && tar -xjf gvisor.tar.bz2 -C /usr/local/bin \
    && rm gvisor.tar.bz2 gvisor.tar.bz2.sha512
