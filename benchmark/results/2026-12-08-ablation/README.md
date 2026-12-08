# 設定對照（2026-12-08）

把 gVisor systrap 的四個功能一次關掉一個，各跑完整一輪，和同一輪的預設值比。這是 [12/3 初步測試](../2026-12-03-ablation-probe/README.md) 的完整版：初步測試只量了兩個指標、各 3 次。

| 代號 | 關掉什麼 | runsc 的旗標 |
|---|---|---|
| `runsc-nopatch` | syscall patching | `--systrap-disable-syscall-patching` |
| `runsc-nodirectfs` | directfs，檔案改成透過 Gofer | `--directfs=false` |
| `runsc-nooverlay` | rootfs overlay | `--overlay2=none` |
| `runsc-hostnet` | netstack，改用 host kernel 的網路堆疊 | `--network=host` |

產生方式：

```powershell
.\benchmark\tools\measure.ps1 -Name 2026-12-08-ablation -Runtimes runc,runsc,runsc-nopatch,runsc-nodirectfs,runsc-nooverlay,runsc-hostnet -NoPlot
python benchmark\run\ablation.py benchmark\results\2026-12-08-ablation
```

六個設定共 750 筆量測，沒有失敗，約 44 分鐘。完整數字在 [`summary.md`](summary.md)，原始資料在 `records.jsonl` 與 `raw/`。

![關掉各功能後相對於預設值的成本倍數](figures/ablation.png)

## 量到的事實

數字是中位數，倍數相對於同一輪的 gVisor 預設值。

1. **syscall patching 影響所有大量發 system call 的工作，但不影響網路。**
   - `getppid()` 從 741 ns 變成 1.92 µs（2.6 倍）。`syscall(SYS_getppid)` 不變（1.88 與 1.94 µs），它本來就改寫不到。
   - open + close 慢 1.3 到 1.8 倍，`fio` 隨機讀寫剩 64% 到 68%。
   - nginx keep-alive 是 10.9K 與 10.6K req/s，`iperf3` 也沒有明確差別。
2. **directfs 只影響 bind mount 上要開檔的操作。**
   - open + close 從 4.50 µs 變成 83.9 µs（19 倍，是 runc 的 104 倍）。建立＋寫入＋刪除從 33.2 µs 變成 301 µs（9.1 倍）。
   - 已經開著的檔案不受影響：`fio` 的四項讀寫都沒有差別。image rootfs 與 tmpfs 上的操作也沒有差別。
3. **rootfs overlay 讓建檔變快，卻讓開既有的檔案變慢。**
   - 在 image rootfs 上建立＋寫入＋刪除：22.7 µs 變成 36.1 µs（關掉後慢 1.6 倍）。
   - 在 image rootfs 上 open + close 既有的檔案：6.93 µs 變成 2.97 µs（關掉後快 2.3 倍）。
4. **netstack 解釋了 `iperf3` 的大部分差距，但只解釋 nginx 的一小部分。**
   - `iperf3`：傳入 33.3 變成 52.7 Gbit/s，傳出 19.7 變成 46.0 Gbit/s，達到 runc 的 86% 與 75%。
   - nginx keep-alive：10.9K 變成 20.6K req/s（1.9 倍），延遲中位數 5.07 變成 2.05 ms。但仍然只有 runc（127K req/s）的 16%。
   - 有兩項反而變差：keep-alive 的 p99 延遲 26.7 變成 37.1 ms；每個 request 開新連線時 6.99K 變成 6.23K req/s。
5. **四個功能都不影響啟動時間與純運算。** 閒置記憶體只有換掉 netstack 時少 2.6 MiB（56.2 對 53.6 MiB）。

和 12/3 的初步測試一致：當時關掉 patching 是 1.90 µs，關掉 directfs 是 85.4 µs。

## 這些結果說明什麼

- 第一輪我們把 nginx 的差距歸因於 netstack，這個說法只對了一部分。換成 host 的網路堆疊後 request 數加倍，但和 runc 還差 6 倍。
- nginx 剩下的差距來自哪裡，這一輪無法判斷。syscall patching 關掉後 nginx 幾乎不變，所以也不是攔截 system call 的那一段路徑。
- directfs 省的是「開檔」這個動作。這和 [host system call 統計](../2026-12-08-host-syscalls/README.md) 看到的一致：關掉後每次 open + close，host 多收到一對 `openat`、`close` 和約 10 次 `futex`。

## 未驗證

- 關掉 rootfs overlay 後，開既有的檔案為什麼變快。
- nginx 在 host 網路堆疊下 p99 延遲與新連線為什麼變差。兩者都只有 3 次量測。
- nginx 新連線的 p99 延遲在關掉 overlay 時是 17.6 ms，預設是 21.7 ms。表格把它標成有差別，但只有 3 次量測，不確定是否穩定。

## 限制

- 和第一輪相同：WSL2 裡的筆電量測，每個指標 3 到 20 次。
- `--network=host` 時容器仍然接在 Docker bridge 上，只是 TCP/IP 改由 host kernel 處理。它放棄了網路這一塊的隔離，這裡只用來找原因，不是建議的設定。
- 一次只關一個功能，沒有量同時關掉多個的情況。
