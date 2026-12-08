# Host system call 統計：2026-12-08-host-syscalls

容器執行一段固定的工作時，host kernel 從這個容器的行程收到的 system call。用 bpftrace 掛在 host kernel 所有 system call 的 tracepoint 上計數，只留下容器行程所在的 cgroup：runc 是容器裡的程式，gVisor 是 Sentry 與 Gofer，Kata 是 QEMU、virtiofsd 與 Kata 自己的 shim。容器啟動的過程不計入。

每次追蹤都包含工作開始前約 2 秒的等待（容器裡每 0.1 秒檢查一次開始訊號），idle 那一節就是這段等待加上 `sleep 1` 的背景值。

環境：kernel 6.6.87.2-microsoft-standard-WSL2，runsc version release-20261130.0，bpftrace v0.20.2。追蹤會拖慢程式，所以這裡只看次數，不看速度。

## idle：`sleep 1`

程式的一次操作：（閒置 1 秒）

| runtime | 程式做了幾次 | host 收到幾次 system call | 每次操作 | 種類 | 最多的幾種 | 由誰發出 |
|---|---|---|---|---|---|---|
| runc | — | 1,024 | — | 25 | `mmap` 18%、`close` 10%、`brk` 7%、`mprotect` 7% | sleep 76%、sh 20%、touch 4% |
| runsc | — | 8,038 | — | 25 | `futex` 28%、`ioctl` 25%、`rt_sigreturn` 13%、`nanosleep` 9% | gvisor_sentry 99%、runsc-fd-parkin 1% |
| runsc-kvm | — | 3,025 | — | 26 | `nanosleep` 25%、`futex` 16%、`rt_sigreturn` 13%、`rt_sigprocmask` 11% | gvisor_sentry 98%、runsc-fd-parkin 2% |
| kata | — | 5,616 | — | 29 | `write` 22%、`epoll_pwait` 22%、`read` 20%、`preadv` 15% | vring_worker 96%、tokio-rt-worker 4%、slog-async-logg 0% |
| runsc-nopatch | — | 7,962 | — | 24 | `futex` 36%、`rt_sigreturn` 18%、`ioctl` 17%、`nanosleep` 10% | gvisor_sentry 99%、runsc-fd-parkin 1% |
| runsc-nodirectfs | — | 9,520 | — | 29 | `futex` 30%、`ioctl` 21%、`nanosleep` 16%、`rt_sigreturn` 11% | exe 99%、runsc-fd-parkin 1% |

## syscall：`syscall_bench 1`

程式的一次操作：一次 getppid

| runtime | 程式做了幾次 | host 收到幾次 system call | 每次操作 | 種類 | 最多的幾種 | 由誰發出 |
|---|---|---|---|---|---|---|
| runc | 9,369,000 | 9,370,002 | 1 | 28 | `getppid` 100%、`mmap` 0%、`close` 0%、`brk` 0% | syscall_bench 100%、sleep 0%、sh 0% |
| runsc | 1,725,000 | 457,440 | 0.265 | 26 | `rt_sigreturn` 96%、`futex` 2%、`epoll_pwait` 0%、`ioctl` 0% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-kvm | 4,983,000 | 7,188 | 0.00144 | 24 | `nanosleep` 53%、`futex` 13%、`epoll_pwait` 7%、`rt_sigreturn` 6% | gvisor_sentry 99%、runsc-fd-parkin 1% |
| kata | 43,590,000 | 5,577 | 0.000128 | 31 | `write` 22%、`epoll_pwait` 21%、`read` 20%、`preadv` 15% | vring_worker 95%、tokio-rt-worker 5%、slog-async-logg 0% |
| runsc-nopatch | 930,000 | 948,717 | 1.02 | 26 | `rt_sigreturn` 98%、`futex` 1%、`epoll_pwait` 0%、`ioctl` 0% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-nodirectfs | 1,733,000 | 490,241 | 0.283 | 30 | `rt_sigreturn` 96%、`futex` 2%、`epoll_pwait` 0%、`ioctl` 0% | exe 100%、runsc-fd-parkin 0% |

- runc：`syscall_getppid` 4,681,000 次、`syscall_getppid_indirect` 4,688,000 次
- runsc：`syscall_getppid` 1,286,000 次、`syscall_getppid_indirect` 439,000 次
- runsc-kvm：`syscall_getppid` 2,499,000 次、`syscall_getppid_indirect` 2,484,000 次
- kata：`syscall_getppid` 21,889,000 次、`syscall_getppid_indirect` 21,701,000 次
- runsc-nopatch：`syscall_getppid` 464,000 次、`syscall_getppid_indirect` 466,000 次
- runsc-nodirectfs：`syscall_getppid` 1,263,000 次、`syscall_getppid_indirect` 470,000 次

## hostfile：`files_bench openclose /data/testfile bind 1`

程式的一次操作：一次 open + close（bind mount）

| runtime | 程式做了幾次 | host 收到幾次 system call | 每次操作 | 種類 | 最多的幾種 | 由誰發出 |
|---|---|---|---|---|---|---|
| runc | 819,100 | 1,639,197 | 2 | 27 | `close` 50%、`openat` 50%、`mmap` 0%、`brk` 0% | files_bench 100%、sleep 0%、sh 0% |
| runsc | 188,100 | 390,925 | 2.08 | 26 | `statx` 96%、`futex` 2%、`ioctl` 1%、`rt_sigreturn` 0% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-kvm | 44,400 | 227,280 | 5.12 | 25 | `statx` 39%、`rt_sigreturn` 20%、`ioctl` 20%、`rt_sigprocmask` 20% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| kata | 11,600 | 156,320 | 13.5 | 31 | `write` 23%、`epoll_pwait` 23%、`read` 23%、`close` 15% | vring_worker 100%、tokio-rt-worker 0%、CPU 0/KVM 0% |
| runsc-nopatch | 127,500 | 523,313 | 4.1 | 26 | `rt_sigreturn` 49%、`statx` 49%、`futex` 1%、`ioctl` 0% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-nodirectfs | 11,100 | 170,614 | 15.4 | 30 | `futex` 68%、`statx` 13%、`openat` 7%、`close` 7% | exe 100%、runsc-fd-parkin 0% |

## fio：`fio --name=trace --filename=/data/trace-fio.dat --size=64m --rw=randread --bs=4k --ioengine=psync --direct=0 --invalidate=0 --runtime=1 --time_based --output-format=json`

程式的一次操作：一次 4 KiB 的 pread（bind mount）

| runtime | 程式做了幾次 | host 收到幾次 system call | 每次操作 | 種類 | 最多的幾種 | 由誰發出 |
|---|---|---|---|---|---|---|
| runc | 1,166,369 | 1,169,344 | 1 | 55 | `pread64` 100%、`mmap` 0%、`newfstatat` 0%、`close` 0% | fio 100%、sleep 0%、sh 0% |
| runsc | 401,638 | 422,982 | 1.05 | 36 | `pread64` 95%、`futex` 2%、`ioctl` 1%、`rt_sigreturn` 0% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-kvm | 82,468 | 338,924 | 4.11 | 26 | `rt_sigreturn` 25%、`ioctl` 25%、`rt_sigprocmask` 25%、`pread64` 24% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| kata | 636,848 | 75,916 | 0.119 | 31 | `write` 25%、`epoll_pwait` 24%、`read` 24%、`preadv` 23% | vring_worker 100%、tokio-rt-worker 0%、slog-async-logg 0% |
| runsc-nopatch | 246,688 | 515,156 | 2.09 | 36 | `rt_sigreturn` 49%、`pread64` 48%、`futex` 2%、`ioctl` 1% | gvisor_sentry 100%、runsc-fd-parkin 0% |
| runsc-nodirectfs | 401,043 | 425,006 | 1.06 | 42 | `pread64` 94%、`futex` 2%、`ioctl` 1%、`nanosleep` 1% | exe 100%、runsc-fd-parkin 0% |

## 容器的 cgroup 裡有哪些行程

「由誰發出」那一欄是執行緒的名稱，所以會比這裡的行程名稱細。

| runtime | 行程 |
|---|---|
| runc | 只有容器裡的程式本身 |
| runsc | exe、gvisor_sentry、runsc-fd-parkin |
| runsc-kvm | (another PID namespace)、exe、gvisor_sentry、runsc-fd-parkin |
| kata | (another PID namespace)、containerd-shim、qemu-system-x86、virtiofsd |
| runsc-nopatch | exe、gvisor_sentry、runsc-fd-parkin |
| runsc-nodirectfs | exe、runsc-fd-parkin |
