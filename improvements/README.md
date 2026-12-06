# gVisor 可以進步的方向（比較分析、挑戰與改進建議）

## 研究問題

綜合 `benchmark/` 的效能評測（對比 `runc`、`gVisor systrap`、`gVisor KVM` 與 `Kata Containers`）以及 `security/` 的安全隔離實測，gVisor 在「輕量隔離」的定位下，究竟在哪些面向落後原生容器或 microVM？針對這些實測瓶頸，我們提出四項具體的改進建議。

---

## 一、橫向比較：gVisor 的強項與弱項

以下數據整理自 `benchmark/results/2026-12-03-round1/summary.md` 與 `benchmark/README.md`（環境：WSL2 Ubuntu 24.04，倍數皆相對於 `runc`）：

| 比較面向 | `runc`（基準） | `gVisor systrap` | `gVisor KVM` | `Kata`（microVM） | 比較結論 |
|---|---|---|---|---|---|
| **純運算（矩陣乘法）** | 1.79 s | 1.0× | 1.0× | 1.0× | 皆無開銷，不經過 Sentry |
| **啟動時間** | 493 ms | 496 ms (1.0×) | 478 ms (1.0×) | 3.36 s (6.8×) | **gVisor 勝**：接近原生，Kata 慢一個量級 |
| **閒置記憶體（含 / 不含 shim）** | 11.9 / 0.965 MiB | 55.6 (4.7×) / 45.2 MiB (47×) | 55.7 (4.7×) / 44.7 MiB (46×) | 249 (21×) / 225 MiB (233×) | **gVisor 勝 Kata**，但扣除 shim 後仍為 `runc` 的 47 倍 |
| **Host 檔案開關（bind mount）** | 785 ns | 4.56 µs (5.8×) | 14.9 µs (19×) | 82.8 µs (106×) | **gVisor 勝 Kata**：directfs 帶來巨大改善（關掉為 109×） |
| **純記憶體檔案（tmpfs 建寫刪）** | 5.08 µs | 31.1 µs (6.1×) | 56.9 µs (11×) | 2.19 µs (0.43×) | **gVisor 輸**：不碰 Host 硬碟仍因 system call 明顯變慢 |
| **System call（`getppid()`）** | 74.6 ns | 746 ns (10×)（`syscall()` 為 25×） | 392 ns (5.3×) | 44.1 ns (0.59×) | **gVisor 輸**：攔截成本高，且 systrap 吃指令寫法 |
| **記憶體配置（`mmap+munmap`）** | 1.80 µs | 21.8 µs (12×) | 11.5 µs (6.4×) | 763 ns (0.42×) | **gVisor 輸**：Sentry 記憶體管理開銷明顯 |
| **小區塊隨機讀寫（`fio` 4 KiB）** | 1.33M / 1.04M IOPS | 讀取 32% / 寫入 36% | 讀取 7% / 寫入 8% | 讀取 74% / 寫入 3% | **gVisor隨機讀取輸 Kata** |
| **網路吞吐量（`iperf3`）** | 61.1 Gbit/s | 傳入 54% / 傳出 30% | 傳入 52% / 傳出 57% | 傳入 109% / 傳出 31% | **gVisor 弱項**：netstack 吞吐量折損大 |
| **HTTP 壓測（nginx keep-alive）** | 126K req/s（p99: 825 µs） | 9%（中位 10× / **p99 32×**） | 21%（中位 4.8× / p99 6.2×） | 9%（p99 10×） | **gVisor 最慘**：高併發下尾端延遲抖動最嚴重 |

**比較總結**：
- **對比 `runc`**：gVisor 在純運算與啟動時間幾乎零代價，但只要頻繁觸發 **system call（含純記憶體 `tmpfs`）、小區塊隨機 I/O、以及網路（`netstack`）**，效能就會大幅落後，且扣除 shim 後單容器常駐記憶體達 `45.2 MiB`（47×）。
- **對比 `Kata`**：兩者強弱剛好互補——gVisor 贏在「啟動快、省記憶體、存取 host 檔案（靠 `directfs`）快」；Kata 則贏在「guest 內部的 system call、`tmpfs`、記憶體配置與隨機讀取」，且 `nginx` p99 延遲（8.50 ms）遠優於 gVisor systrap（26.4 ms）。
- **對比內部兩個 platform**：`systrap` 與 `KVM` 互有勝負，沒有單一 platform 能全面領先。

---

## 二、歸納出的核心挑戰（Challenges）

1. **網路（netstack）尾端延遲劇烈與高頻小區塊 I/O 瓶頸**
   - `nginx keep-alive` 吞吐量僅剩 `runc` 的 9%（systrap），中位數延遲為 10×（5.00 ms），**p99 延遲更飆升至 32×（26.4 ms）**，是 Kata（8.50 ms）的三倍以上，顯示高併發下的尾端延遲抖動嚴重。
   - `fio` 4 KiB 隨機讀寫僅剩 32%–36%（systrap）與 7%–8%（KVM）。相較 2019 年論文，gVisor 靠 `directfs` 把 host 檔案 metadata 成本從 216× 壓到 5.8×，但網路吞吐量（30%–57%）相較 2019 年（34%）幾乎停滯。
2. **systrap 攔截成本、指令改寫限制與高密度記憶體開銷**
   - 即使是不碰 Host 硬碟的 `tmpfs` 建寫刪，gVisor 仍慢 6.1×（systrap）到 11×（KVM）；`systrap` 的 syscall patching 又只認得 `mov $N,%eax; syscall` 序列，改用 `syscall()` 函式呼叫時延遲直接從 `0.73 µs` 暴增至 `1.91 µs`（25×）。
   - 在 WSL2 預設網路模式下，`systrap` 會與 WSL 的 seccomp 過濾器衝突（`EBUSY`）導致無法啟動，且 Docker 僅回報誤導性的 `out of memory`（此現象已在 `benchmark/` 與 `ai-llm/` 兩台不同機器上獨立重現）。
   - 扣除 `containerd shim` 後，單一閒置 gVisor 容器仍佔用 `45.2 MiB`（`runc` 僅 `0.965 MiB`，相差 47×）。在 `ai-llm/` 第四輪的 8 個 `systrap` session 併發實測中也顯示明顯的記憶體與延遲取捨：若只保留容器（320.0 MiB PSS），第二波回覆延遲達 `2856.3 ms`；若為壓低延遲至 `190.8 ms` 而同時保留容器與 Python，合計 PSS 則升至 `790.8 MiB`。
3. **Linux ABI 相容性落後與細微語意落差**（來源：`security/` 實驗報告）
   - Sentry 模擬的 kernel 版本停留在 `4.19.0-gvisor`，現代非同步介面 `io_uring_setup()` 預設回傳 `EPERM`。
   - 唯讀檔案寫入失敗時，`runc` 回傳 `Read-only file system`，`runsc` 回傳 `Permission denied`，存在行為差異。
4. **核心隔離無法取代最小權限設定**（來源：`security/` 實驗報告）
   - 掛載 read-write bind mount（`-v :rw`）時，即使在 gVisor 隔離下仍可修改 host 檔案。

---

## 三、我們提出的改進建議（Improvement Proposals）

### 建議 1：重構 netstack 資料路徑以壓低 p99 延遲，並強化小區塊 I/O 批次化
- **針對痛點**：`nginx` 吞吐量剩 9%、**p99 延遲飆至 32×（26.4 ms）**、`fio` 4 KiB 隨機讀寫落後。
- **具體方向**：
  - 減少使用者空間 `netstack` 的封包記憶體複製（Zero-copy），並探索在安全邊界內結合 AF_XDP 或輕量核心輔助，壓低高併發排程與 Go GC 停頓造成的尾端延遲。
  - 在 `directfs` 已解決單次開檔瓶頸的基礎上，進一步針對小區塊隨機 I/O 強化 Sentry 端的請求合併（batching）與快取策略，減少 context switch 次數。

### 建議 2：放寬 systrap 指令改寫、優化 Sentry 常駐記憶體與錯誤診斷
- **針對痛點**：`syscall()` 呼叫慢 25×、`tmpfs` 仍慢 6.1×–11×、WSL2 下 `EBUSY` 誤報成 `out of memory`、扣除 shim 後單容器佔用 `45.2 MiB`（47×）。
- **具體方向**：
  - 擴大 `systrap` trampoline 的指令樣式辨識範圍，避免非標準 libc 呼叫或靜態編譯程式落回慢速路徑，並持續壓低進出 Sentry 的固定開銷。
  - 針對高密度沙盒場景，探索瘦身 Sentry 元件或共享唯讀記憶體頁，降低單容器常駐記憶體開銷。
  - 當偵測到 host 已佔用 seccomp user notification listener 時，向容器引擎回傳明確的衝突診斷訊息，或提供自動切換/降級建議。

### 建議 3：以白名單受控開放現代 Linux ABI，並對齊錯誤碼語意
- **針對痛點**：`io_uring` 預設封鎖、唯讀檔案錯誤碼不一致、tracing log 未記錄被擋下的 system call。
- **具體方向**：
  - 針對 `io_uring` 等攻擊面大但高效能應用高度依賴的介面，建議透過細粒度白名單（僅開放基礎檔案與網路讀寫操作）逐步支援，而非全面封鎖。
  - 持續對齊 Sentry 與主線 Linux 的 `errno` 語意，並讓被安全政策攔截的 system call 也能在 Sentry tracing log 中留下紀錄以利除錯。

### 建議 4：內建高風險掛載警示與沙盒內 Runtime Monitoring
- **針對痛點**：`-v :rw` 過度授權仍會導致 host 檔案被竄改。
- **具體方向**：
  - 在 `runsc` 啟動階段對高風險的 host 路徑掛載提供風險警示，並在沙盒內整合輕量級 Runtime Monitoring，於人為權限設定疏失時提供即時異常偵測作為第二道防線。