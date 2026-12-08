#!/usr/bin/env bash
# Which ioctl requests does the Sentry make on the KVM platform while a program opens host files?
# KVM_RUN is _IO(0xAE, 0x80) = 0xae80 = 44672.
docker rm -f vtb-ioctl >/dev/null 2>&1
docker run -d --name vtb-ioctl --runtime=runsc-kvm --cpus 2 --memory 2g -v /var/lib/vtbench/vol:/data \
    vt-bench sh -c 'sleep 6; files_bench openclose /data/testfile bind 1; sleep 30' >/dev/null
sleep 3
timeout -s INT 8 bpftrace -q -e '
tracepoint:syscalls:sys_enter_ioctl /comm == "gvisor_sentry"/ { @ioctl_request[args->cmd] = count(); }
END { printf("ioctl requests by gvisor_sentry (request number: count)\n"); }'
docker logs vtb-ioctl 2>&1 | tail -n 2
docker rm -f vtb-ioctl >/dev/null
