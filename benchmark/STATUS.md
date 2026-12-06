# benchmark 狀態

最後更新：2026-12-07

## 可以引用的結論

第一輪量測完成。來源是 [`results/2026-12-03-round1/summary.md`](results/2026-12-03-round1/summary.md)（各次量測的中位數），說明在 [`README.md`](README.md) 的「第一輪結果」。引用前請先看該節的「量測的限制」：所有數字都是在 WSL2 這台 VM 裡量的，用到 KVM 的組別是巢狀虛擬化。

倍數都是相對於 runc，同一個容器映像檔、每個容器限制 2 CPU 與 2 GiB。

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

已驗證的機制（來源：[`results/2026-12-03-ablation-probe/README.md`](results/2026-12-03-ablation-probe/README.md)，每個組合只跑 3 次）：
- systrap 會改寫 `mov $N,%eax; syscall` 指令序列來加速 system call。不符合這個序列的呼叫（例如經由 `syscall()` 函式），或用 `--systrap-disable-syscall-patching` 關掉改寫，一次 `getppid` 是 1.9 µs 而不是 0.73 µs。
- directfs 是 gVisor 檔案 metadata 操作變快的主因。用 `--directfs=false` 關掉後，bind mount 上的 open + close 從 4.54 µs 變成 85.4 µs，約為 runc 的 109 倍。

環境方面已驗證（詳見 [`README.md`](README.md) 的「已知問題」）：
- 實驗環境是 WSL2（kernel 6.6.87.2）內的 Ubuntu 24.04。runc、gVisor systrap、gVisor KVM platform（runsc release-20261130.0）、Kata Containers 4.4.0（QEMU）都透過 Docker 29.10.1 執行。
- gVisor 預設的 systrap platform 在 WSL2 的 mirrored 網路模式下無法啟動。原因是 WSL 在每個行程上裝了 seccomp 過濾器，systrap 要安裝自己的 seccomp user notification listener 時 kernel 回傳 `EBUSY`。Docker 顯示的錯誤訊息是誤導的 `out of memory`。把 WSL 的網路模式設成 `none` 後過濾器消失，所有量測都在這個模式下進行。

Young et al.（HotCloud '19）的數字已對照論文原文，整理在 `README.md` 的「先前研究的數字」。

未驗證（我們的推測，還沒有實驗支持）：
- KVM platform 在 page fault 與 host 檔案操作上比 systrap 慢，是巢狀虛擬化造成的。
- Kata 的 system call 比 runc 快，是因為 Kata 的 guest kernel 沒有開 Spectre 類的緩解措施。兩邊 kernel 的設定差異已確認，因果關係沒有。
- WSL 的 seccomp 過濾器是為了攔截 `bind()` 而裝的。這是其他專案的回報。

## 進行中

- 12/8 報告：四張英文投影片在 [`presentation/slides/benchmark-slides.pptx`](presentation/slides/benchmark-slides.pptx)，版面照全組的簡報，講稿與數字來源在 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)。負責組員尚未審閱，也還沒匯入全組的簡報。
- 完整的設定對照：platform、syscall patching、directfs、rootfs overlay、網路模式（預計 2026-12-20 完成）。
- Host system call 統計：gVisor 實際對 host kernel 發出哪些 system call（預計 2026-12-20 完成）。`security/` 已回覆不做全體統計，由我們量；會參考他們的 `security/experiments/host_trace/run_trace.sh`。

## 需要其他子題提供

- 全組：報告順序要確認。簡報目錄頁是 roadmap → AI & LLM → benchmark → security → improvements，但 `roadmap/presentation/2026-12-08.md` 的最後一句與 `ai-llm/presentation/2026-12-08.md` 的第一句都假設 benchmark 緊接在 roadmap 之後。兩種順序我們都能配合，見 [`presentation/2026-12-08.md`](presentation/2026-12-08.md) 的「待全組確認」。
- `security/`、`ai-llm/`：先前的兩個問題都已在你們的 `STATUS.md` 得到回覆，目前沒有其他需求。

## 可以提供給其他子題

- 圖（中文）：`benchmark/results/2026-12-03-round1/figures/`。`01_overview.png` 是所有指標相對於 runc 的倍數，`02` 到 `06` 是分項的長條圖，`slide_` 開頭的兩張是精簡過的版本。
- 圖（英文，給投影片用）：`benchmark/presentation/slides/`。`cost_table.png` 是八列的成本倍數表，`startup.png`、`idle_memory.png`、`syscall_patching.png`、`directfs.png` 是長條圖。
- 圖的配色在 2026-12-07 改成和 `ai-llm/` 的圖一致：runc 藍、gVisor systrap 綠、gVisor KVM 橘，Kata 是紫色。數字沒有變。
- 引用閒置記憶體時，建議用差值：每個 gVisor sandbox 比 runc 多約 44 MiB（55.6 對 11.9 MiB）。「不含 shim 是 runc 的 47 倍」在算術上沒錯，但分母是一個只跑 `sleep` 的容器（0.96 MiB），倍數會隨容器裡跑什麼而變。
- 原始資料：同一個資料夾的 `records.jsonl`（每一筆量測）與 `raw/`（每個容器的原始輸出）。
- `improvements/`：上表與「已驗證的機制」可以當作改進方向的依據。網路（netstack）與小區塊的隨機 I/O 是目前差距最大的兩項；syscall patching 只對特定的指令序列有效。
- `roadmap/`：directfs 取代經過 Gofer 的檔案存取、systrap 的 syscall patching，這兩項的效果我們都有數字。我們沒有量 ptrace platform。systrap 與 WSL2 衝突的案例可以當作相容性限制的實例。
- 各 runtime 的安裝腳本在 `benchmark/setup/`。在 WSL2 上使用 gVisor 要先看 `README.md` 的「已知問題」。
- 需要額外的量測可以提出，在 12/20 前都能加。加一個工作負載的方法是在 `benchmark/run/bench.py` 加一個函式。
