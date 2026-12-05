# AI agent 連續工具呼叫的環境重用實驗

正式量測 36 個 session、360 次工具呼叫，全部得到預期的營收答案。
使用與首輪相同的 image ID 與 100,000 筆合成銷售資料，容器皆限制 2 CPU、2 GiB、64 PID，關閉網路。整輪在同一台 WSL2 筆電的離線模式完成。

## 每次重建與兩種重用

A 每次新建容器與 Python。B 同一容器每次啟動子 Python。C 同一容器與同一 Python 程序處理所有請求。三組使用同一個簡單的 stdin/stdout 協定。A 和 B 使用同一個子程序路徑，B 和 C 的差異包含程序啟動、程序間通訊與保留 Python 狀態。

每組先試跑 2 次呼叫。正式組每個 session 連做 10 次，六種條件每輪各做一次，輪換順序使每個條件在每個位置出現相同次數。總時間從建立首個容器前到最後的 Docker client 結束，包含結束容器的成本。

| Runtime | 執行方式 | 10 次總耗時中位數（min–max） | 同輪與 A 比的省時比例中位數 |
|---|---|---:|---:|
| runc | New container and Python | 16.17 s （15.49–17.09） | 0.0% |
| runc | Reuse container only | 8.45 s （7.53–9.09） | 48.1% |
| runc | Reuse container and Python | 1.72 s （1.68–1.94） | 89.3% |
| gVisor systrap | New container and Python | 20.48 s （20.20–22.11） | 0.0% |
| gVisor systrap | Reuse container only | 11.48 s （11.02–11.73） | 44.7% |
| gVisor systrap | Reuse container and Python | 2.24 s （2.09–2.61） | 89.4% |

| Runtime | A → B 每輪省下時間中位數 | B → C 每輪省下時間中位數 |
|---|---:|---:|
| runc | 8.01 s（6.56–8.47） | 6.74 s（5.84–7.32） |
| gVisor systrap | 9.11 s（8.66–10.92） | 9.06 s（8.91–9.63） |

兩個差值都在同一輪內計算後再取中位數。若範圍跨過 0，代表不是每輪都省時。

![累積工具呼叫時間](cumulative.png)

圖的時間截止於收到第 N 個答案，與表格中包含結束成本的總時間不同。圖上各點皆取各 session 的中位數。

| Runtime | 執行方式 | 第 1 次 import | 第 2–10 次 import |
|---|---|---:|---:|
| runc | New container and Python | 541.46 ms | 535.072 ms |
| runc | Reuse container only | 555.36 ms | 519.033 ms |
| runc | Reuse container and Python | 472.97 ms | 0.006 ms |
| gVisor systrap | New container and Python | 847.37 ms | 851.577 ms |
| gVisor systrap | Reuse container only | 907.91 ms | 702.034 ms |
| gVisor systrap | Reuse container and Python | 812.86 ms | 0.006 ms |

表中第 2–10 次先取各 session 的中位數，再跨 session 取中位數。每次都重新讀取 CSV、計算與驗證。長駐組可保留已載入的套件，因此其後續 import 計時主要是取用已載入模組的成本。這個比較無法獨立估計底層 system call 或檔案讀取造成多少差異。

結果適用於同一 session 連續執行固定 Python 任務。重用會保留程序狀態，跨使用者隔離、閒置的記憶體成本、checkpoint/restore、LLM 回應和 KVM 不在本次比較。主機 page cache 持續保留，未控制 Windows 背景負載。

原始資料與驗證見 [sessions.jsonl](sessions.jsonl)、[meta.json](meta.json)、[metrics.json](metrics.json)、[paired_comparisons.json](paired_comparisons.json) 與 [completion.json](completion.json)。
