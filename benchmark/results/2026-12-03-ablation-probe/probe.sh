#!/usr/bin/env bash
# Quick probes with single gVisor features switched off: three 2-second runs each.
# Run as root in measurement mode (WSL networkingMode=none). Output: output.txt.
set -u
here=$(cd "$(dirname "$0")" && pwd)
grep Seccomp_filters /proc/1/status
bash "$here/../../setup/04_ablation_runtimes.sh" 2>&1 | tail -n 1
L="--cpus 2 --memory 2g"
echo "##### system call cost, with and without syscall patching"
for rep in 1 2 3; do
    for rt in runsc runsc-nopatch; do
        docker run --rm --runtime=$rt $L vt-bench syscall_bench 2 2>&1 | sed "s/^/$rt rep$rep /"
    done
done
echo "##### file operations on a bind mount and on the image rootfs, with and without directfs"
for rep in 1 2 3; do
    for rt in runsc runsc-nodirectfs; do
        docker run --rm --runtime=$rt $L -v /var/lib/vtbench/vol:/data vt-bench sh -c '
            files_bench openclose /data/testfile bind 2
            files_bench createunlink /data bind 2
            files_bench openclose /opt/vtbench/testfile rootfs 2' 2>&1 | sed "s/^/$rt rep$rep /"
    done
done
