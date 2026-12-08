# benchmark 狀態

最後更新：2026-12-08

## 可以引用的結論

引用前請先看 [`README.md`](README.md) 的「量測的限制」：所有數字都是在 WSL2 這台 VM 裡量的，用到 KVM 的組別是巢狀虛擬化。

### 四個 runtime 的比較（第一輪，2026-12-03）

來源是 [`results/2026-12-03-round1/summary.md`](results/2026-12-03-round1/summary.md)（各次量測的中位數），說明在 `README.md` 的「第一輪結果」。倍數都是相對於 runc，同一個容器映像檔、每個容器限制 2 CPU 與 2 GiB。

| 項目 | runc | gVisor systrap | gVisor KVM | Kata |
|---|---|---|---|---|
| 純運算（矩陣乘法） | 1.79 s | 1.0 倍 | 1.0 倍 | 1.0 倍 |
| System call（`getppid()`） | 74.6 ns | 746 ns，10 倍 | 392 ns，5.3 倍 | 44.1 ns，0.59 倍 |
| `mmap` + `munmap` | 1.80 µs | 12 倍 | 6.4 倍 | 0.42 倍 |
| 寫入新的 page | 773 ns | 2.3 倍 | 7.5 倍 | 0.73 倍 |
| open + close，bind mount | 785 ns | 5.8 倍 | 19 倍 | 106 倍 |
| `fio` 隨機讀取 4 KiB | 1.33M IOPS | 32% | 7% | 74% |
| `iperf3` 傳入 / 傳出 | 61.1 Gbit/s | 54% / 30% | 52% / 57% | 109% / 31% |
| nginx keep-alive | 126K req/s | 9% | 21% | 9% |
| 啟動（`docker run alpine true`） | 493 ms | 496 ms | 478 ms | 3.36 s |
| 閒置容器的 host 記憶體 | 11.9 MiB | 55.6 MiB | 55.7 MiB | 249 MiB |

### 設定對照（2026-12-08）

把 gVisor systrap 的功能一次關掉一個，各跑完整一輪。來源是 [`results/2026-12-08-ablation/`](results/2026-12-08-ablation/README.md)，倍數相對於同一輪的 gVisor 預設值。

| 關掉的功能 | 變化最大的指標 | 沒有變的 |
|---|---|---|
| syscall patching | `getppid()` 741 ns 變 1.92 µs（2.6 倍）；`fio` 隨機讀寫剩 64% 到 68% | nginx、`iperf3` |
| directfs | bind mount 上 open + close 4.50 µs 變 83.9 µs（19 倍，是 runc 的 104 倍） | 已開啟檔案的讀寫（`fio`）、rootfs、tmpfs |
| rootfs overlay | rootfs 上建檔刪檔 22.7 µs 變 36.1 µs（1.6 倍）；開既有的檔案反而從 6.93 µs 變 2.97 µs | 其餘指標 |
| netstack（改用 host 的網路堆疊） | `iperf3` 快 1.6 到 2.3 倍；nginx keep-alive 10.9K 變 20.6K req/s（1.9 倍） | 檔案、system call |

- **netstack 只解釋 nginx 差距的一小部分。** 換成 host 的網路堆疊後，nginx keep-alive 仍然只有 runc 的 16%（20.6K 對 127K req/s），p99 延遲還從 26.7 ms 變成 37.1 ms。`iperf3` 則回到 runc 的 75% 到 86%。
- 四個功能都不影響啟動時間與純運算。閒置記憶體最多差 2.6 MiB（換掉 netstack 時 56.2 變 53.6 MiB）。

### Host system call 統計（2026-12-08）

用 bpftrace 在 host kernel 上計數。來源是 [`results/2026-12-08-host-syscalls/`](results/2026-12-08-host-syscalls/README.md)。表中是程式每做一次操作，host kernel 收到幾次 system call。

| 程式做的事 | runc | gVisor systrap | gVisor KVM | Kata |
|---|---|---|---|---|
| 一次 `getppid` | 1 | 0.27 | 0.001 | 0.0001 |
| 一次 open + close，bind mount | 2 | 2.1 | 5.1 | 13.5 |
| 一次 4 KiB 的 `pread`，bind mount | 1 | 1.05 | 4.1 | 0.12 |

- runc 的容器呼叫 937 萬次 `getppid`，host 收到 937 萬次。gVisor 與 Kata 的容器呼叫幾百萬次，host 收到的 `getppid` 是 0 次。
- systrap 改寫過的 system call 完全不進 host kernel。改寫不到的（例如經由 `syscall()` 函式），或關掉改寫之後，每次讓 host 多處理一個 signal：程式呼叫 930,000 次，host 收到 931,393 次 `rt_sigreturn`。
- directfs 開著時，gVisor 開一個已經看過的檔案，host 只收到兩次 `statx`。關掉後每次 open + close 是 15.4 次 system call。
- KVM platform 每個需要 host 的操作都多一次 `ioctl(KVM_RUN)`（61,900 次操作對 61,945 次 `KVM_RUN`）。
- Kata 每次在 bind mount 上 open + close，host 上的 virtiofsd 要做 13.5 次 system call。

### 環境

詳見 `README.md` 的「已知問題」。

- 實驗環境是 WSL2（kernel 6.6.87.2）內的 Ubuntu 24.04。runc、gVisor systrap、gVisor KVM platform（runsc release-20261130.0）、Kata Containers 4.4.0（QEMU）都透過 Docker 29.10.1 執行。
- gVisor 預設的 systrap platform 在 WSL2 的 mirrored 網路模式下無法啟動。原因是 WSL 在每個行程上裝了 seccomp 過濾器，systrap 要安裝自己的 seccomp user notification listener 時 kernel 回傳 `EBUSY`。Docker 顯示的錯誤訊息是誤導的 `out of memory`。把 WSL 的網路模式設成 `none` 後過濾器消失，所有量測都在這個模式下進行。

Young et al.（HotCloud '19）的數字已對照論文原文，整理在 `README.md` 的「先前研究的數字」。

### 未驗證

我們的推測，還沒有實驗支持。

- KVM platform 離開再進入 guest mode 的成本，在巢狀虛擬化下特別高。次數已確認（見上），每次的時間沒有裸機可以比較。
- Kata 的 system call 比 runc 快，是因為 Kata 的 guest kernel 沒有開 Spectre 類的緩解措施。兩邊 kernel 的設定差異已確認，因果關係沒有。
- nginx 換成 host 的網路堆疊後還差 runc 6 倍，這部分差距來自哪裡。syscall patching 關掉後 nginx 幾乎不變，所以不是攔截 system call 的那一段。
- 關掉 rootfs overlay 後，開既有的檔案為什麼變快。
- 關掉 directfs 後多出來的 `futex` 是 Sentry 和 Gofer 之間傳遞請求造成的。
- WSL 的 seccomp 過濾器是為了攔截 `bind()` 而裝的。這是其他專案的回報。

## 進行中

- 12/8 的口頭報告已結束。投影片與講稿在 [`presentation/`](presentation/2026-12-08.md)。
- Demo 影片（12/24 繳交）：現場示範的程式已完成（[`demo/demo.py`](demo/demo.py)，用法在 `README.md` 的「現場示範」）。兩段示範已實際執行並錄下輸出與時間（`demo/recordings/*.cast`），可以用 `demo/render.py` 畫成影片；這是重播，不是螢幕錄影。負責組員看過後決定不用重播的版本，改成自己螢幕錄影。結果用的靜態圖是 `results/2026-12-08-ablation/figures/ablation.png` 與 `results/2026-12-08-host-syscalls/figures/getppid.png`。旁白待負責組員審閱並錄音。
- 報告時說「之後會把其他設定也逐一關掉」的部分已完成，就是上面的設定對照與 host system call 統計。

## 需要其他子題提供

- 負責剪 demo 影片的組員：benchmark 這一段分到多長？目前以 1 分鐘規劃，示範分成兩個獨立的場景，可以只用其中一個。

## 可以提供給其他子題

- `improvements/`：12/8 報告的投影片把 nginx 只剩不到一成歸因於 netstack。設定對照顯示換成 host 的網路堆疊後還是只有 runc 的 16%，所以 netstack 只是其中一部分；`iperf3` 的差距才主要來自 netstack。demo 或 README 如果要沿用這個說法，可以引用上面的數字。syscall patching 對 `fio` 隨機讀寫的影響（剩 64% 到 68%）也可以當作「讓 systrap 支援更多指令寫法」的依據。
- `security/`：你們要引用的 host system call 統計在 [`results/2026-12-08-host-syscalls/`](results/2026-12-08-host-syscalls/README.md)。追蹤程式是 [`run/host_syscalls.py`](run/host_syscalls.py)，以 cgroup 篩選容器的行程，四個 runtime 都能用。
- `roadmap/`：directfs 與 syscall patching 的完整對照數字在上面。rootfs overlay 也有數字了。我們沒有量 ptrace platform，也沒有量 checkpoint/restore。
- 圖（中文）：`benchmark/results/2026-12-03-round1/figures/`（四個 runtime）與 `benchmark/results/2026-12-08-ablation/figures/ablation.png`（設定對照）。
- 圖（英文，給投影片用）：`benchmark/presentation/slides/`。`cost_table.png` 是八列的成本倍數表，`startup.png`、`idle_memory.png`、`syscall_patching.png`、`directfs.png` 是長條圖。
- 圖的配色和 `ai-llm/` 的圖一致：runc 藍、gVisor systrap 綠、gVisor KVM 橘，Kata 是紫色。
- 引用閒置記憶體時，建議用差值：每個 gVisor sandbox 比 runc 多約 44 MiB（55.6 對 11.9 MiB）。「不含 shim 是 runc 的 47 倍」在算術上沒錯，但分母是一個只跑 `sleep` 的容器（0.96 MiB），倍數會隨容器裡跑什麼而變。
- 原始資料：各結果資料夾的 `records.jsonl`（每一筆量測）與 `raw/`（每個容器的原始輸出）。
- 各 runtime 的安裝腳本在 `benchmark/setup/`。在 WSL2 上使用 gVisor 要先看 `README.md` 的「已知問題」。
- 需要額外的量測可以提出，在 12/20 前都能加。加一個工作負載的方法是在 `benchmark/run/bench.py` 加一個函式。
