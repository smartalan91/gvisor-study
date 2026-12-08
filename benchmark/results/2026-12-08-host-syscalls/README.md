# Host system call 統計（2026-12-08）

容器裡的程式做同樣的事，host kernel 實際收到哪些 system call、各幾次？這裡的 host kernel 是所有容器共用的那一個，也就是 WSL2 的 Linux kernel。

產生方式（先在有網路時執行一次 [`setup/05_tracing.sh`](../../setup/05_tracing.sh) 安裝 bpftrace）：

```powershell
.\benchmark\tools\trace.ps1 -Name 2026-12-08-host-syscalls -Runtimes runc,runsc,runsc-kvm,kata,runsc-nopatch,runsc-nodirectfs
```

六個設定、四種工作，共 24 次追蹤，沒有失敗。每一列的數字在 [`summary.md`](summary.md)，每個 system call 的次數在 `host_syscalls.json`。

![容器呼叫 getppid 時 host kernel 收到的 system call](figures/getppid.png)

這張圖由 `python benchmark\run\host_calls_figure.py benchmark\results\2026-12-08-host-syscalls` 產生。

## 方法

程式是 [`run/host_syscalls.py`](../../run/host_syscalls.py)。

1. 啟動容器，讓它停在一個開始訊號前面。
2. 用 bpftrace 掛上 host kernel 全部 346 個 system call 的 tracepoint，以 cgroup、執行緒名稱、system call 分組計數。
3. 放行，程式跑 1 秒的測試。程式回報做完後停止追蹤。
4. 只留下 Docker 為這個容器建立的 cgroup。裡面的行程：runc 是容器裡的程式；gVisor 是 Sentry 與 Gofer；Kata 是 QEMU、virtiofsd 和 Kata 自己的 shim。

要注意的地方：

- 容器啟動的過程不計入。每次追蹤包含開始前約 2 秒的等待，`summary.md` 的 idle 一節就是這段背景值（1 千到 1 萬次）。
- runc 與 gVisor 的 containerd shim 在別的 cgroup，沒有計入。
- 另外掛了 `raw_syscalls:sys_enter` 當對照，兩種算法的總數相差不到 2.1%。
- 追蹤會拖慢程式，所以只看次數，不看速度。
- 每個組合只追蹤一次。同一天稍早只跑四個 runtime 的另一次追蹤，每次操作的次數幾乎相同（0.28、2.08、5.09、13.5）；那次的檔案沒有留下。

## 量到的事實

「每次操作」是 host 收到的次數除以程式自己回報的操作次數。

| 程式做的事 | runc | gVisor systrap | gVisor KVM | Kata |
|---|---|---|---|---|
| 一次 `getppid`（`getppid()` 與 `syscall()` 兩種寫法合計） | 1（`getppid`） | 0.27（`rt_sigreturn`） | 0.001 | 0.0001 |
| 一次 open + close，bind mount | 2（`openat`、`close`） | 2.1（`statx` ×2） | 5.1（`statx` ×2、`ioctl`、`rt_sigprocmask`、`rt_sigreturn`） | 13.5 |
| 一次 4 KiB 的 `pread`，bind mount | 1（`pread64`） | 1.05（`pread64`） | 4.1（`pread64`、`ioctl`、`rt_sigprocmask`、`rt_sigreturn`） | 0.12 |

1. **runc：程式發幾次，host 就收到幾次。** 937 萬次 `getppid` 全部進到 host kernel。
2. **gVisor：程式的 `getppid` 一次都沒有到 host。** 所有 gVisor 與 Kata 的追蹤裡，host 收到的 `getppid` 是 0 或 1 次。
3. **systrap 改寫過的 system call 完全不進 host kernel；改寫不到的，每次讓 host 多處理一個 signal。**
   - 預設：程式用 `getppid()` 呼叫 1,286,000 次、用 `syscall()` 呼叫 439,000 次，host 收到 440,051 次 `rt_sigreturn`，和後者的次數相符。
   - 關掉 patching：程式共呼叫 930,000 次，host 收到 931,393 次 `rt_sigreturn`。
4. **directfs 開著時，gVisor 開一個已經看過的檔案，host 只收到兩次 `statx`。** 關掉後每次 open + close 變成 `openat`、`close` 各一次，`statx` 兩次，另外約 10 次 `futex`，共 15.4 次。
5. **讀已經開著的檔案，gVisor 每次轉成一次 host 的 `pread64`，有沒有 directfs 都一樣**（1.05 與 1.06）。
6. **KVM platform 每次需要 host 的操作，都多一次 `ioctl`、`rt_sigprocmask`、`rt_sigreturn`。** 另外單獨追蹤了 `ioctl` 的參數（[`kvm_ioctl.sh`](kvm_ioctl.sh)）：61,900 次 open + close 期間 Sentry 發了 61,945 次 `ioctl`，全部是 `KVM_RUN`（0xae80）。也就是每個這樣的操作都要離開 guest mode 再進去一次。這個檢查是在 WSL 平常的網路模式下做的（KVM platform 在那個模式下可以執行），只看次數。
7. **Kata：guest 裡的 system call 不會到 host。** 4,359 萬次 `getppid` 期間 host 只收到 5,577 次 system call，和閒置時的 5,616 次差不多。
8. **Kata 每次在 bind mount 上 open + close，host 收到 13.5 次 system call**，都來自 virtiofsd 的執行緒：`read`、`write`、`epoll_pwait` 各約 3 次，`close` 2 次，`open_by_handle_at` 與 `dup` 各 1 次。

## 和效能數字的對應

- [第一輪](../2026-12-03-round1/summary.md) 的 `getppid()` 746 ns 對 `syscall()` 1.91 µs：差別就是事實 3 的那一個 signal。
- [設定對照](../2026-12-08-ablation/README.md) 的 directfs（4.50 µs 對 83.9 µs）：差別是事實 4 多出來的 13 次 system call，其中 `futex` 佔大部分。
- 設定對照裡 `fio` 不受 directfs 影響：對應事實 5。
- 第一輪 KVM platform 開 host 的檔案比 systrap 慢（14.9 µs 對 4.56 µs）：對應事實 6。
- 第一輪 Kata 開 host 的檔案最慢（82.8 µs）：對應事實 8。

## 未驗證

- 關掉 directfs 後多出來的 `futex` 是 Sentry 和 Gofer 之間傳遞請求造成的。次數會隨操作次數增加，但這次的分組方式分不出是誰發的：關掉 directfs 時兩個行程的執行緒都叫 `exe`。
- KVM platform 離開再進入 guest mode 的成本，在巢狀虛擬化下特別高。這次確認了次數，沒有裸機可以比較每次的時間。
- Kata 的 `pread` 很少到 host（每次 0.12），是因為 guest kernel 的 page cache 先擋下了。

## 限制

- 工作都是 1 秒的 micro-benchmark，不是完整的應用程式。
- 「種類」一欄包含容器裡 shell 等待與啟動測試程式時發出的 system call，所以 runc 也有二十幾種（`fio` 是 55 種）。要比較 gVisor 對 host 開放的 system call 範圍，應該看 runsc 的 seccomp 規則，這裡沒有做。
- `security/` 子題用同樣的工具追蹤了 `splice` 與 `uname` 兩個 tracepoint（`security/STATUS.md`），結論方向一致：容器裡的呼叫不會原樣到達 host kernel。
