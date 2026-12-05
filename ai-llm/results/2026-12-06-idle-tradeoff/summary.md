# AI 工具呼叫有空檔時的記憶體與回覆速度

正式量測 36 組，每組呼叫兩次相同工具，兩次之間等待 5 秒。72 次 CSV 摘要均符合預期，共保存 72 筆空檔記憶體快照。

每個 runtime 比較三種做法。A 完成第一個任務後關閉容器，下一次請求抵達才重建；B 保留容器，每次新開子 Python；C 同時保留容器與 Python。沿用首輪 image ID、100,000 筆合成資料與容器限制，每個條件 6 組，順序在各輪平衡。全部在同一台 WSL2 筆電執行。

## 實測

| Runtime | 空檔策略 | 1 秒 PSS | 4 秒 PSS | 下一次回覆時間（min–max） |
|---|---|---:|---:|---:|
| runc | 關閉容器 | 0.0 MiB | 0.0 MiB | 2029.5 ms （1862.3–2219.8） |
| runc | 只保留容器 | 26.9 MiB | 26.9 MiB | 1103.1 ms （1053.1–1161.3） |
| runc | 保留容器與 Python | 83.1 MiB | 83.1 MiB | 46.6 ms （36.7–68.1） |
| gVisor systrap | 關閉容器 | 0.0 MiB | 0.0 MiB | 2867.6 ms （2504.5–3106.7） |
| gVisor systrap | 只保留容器 | 89.0 MiB | 89.0 MiB | 1608.7 ms （1520.3–2083.0） |
| gVisor systrap | 保留容器與 Python | 189.2 MiB | 189.2 MiB | 70.4 ms （49.9–76.7） |

皆為中位數。下一次回覆計時從 5 秒空檔結束、第二次請求抵達開始，直到答案收到為止。A 的回覆時間包含重新啟動容器，所有組別都包含重新讀 CSV、計算和答案驗證。

| Runtime | 策略改變 | 4 秒時多用 PSS | 下一次省下時間 |
|---|---|---:|---:|
| runc | A → B | 26.9 MiB （26.8–27.0） | 917.4 ms （701.0–1153.5） |
| runc | B → C | 56.1 MiB （55.9–56.5） | 1053.5 ms （984.9–1117.3） |
| gVisor systrap | A → B | 89.0 MiB （88.7–89.2） | 1144.5 ms （613.5–1454.8） |
| gVisor systrap | B → C | 100.2 MiB （98.7–101.0） | 1534.0 ms （1445.3–2033.0） |

同一輪先算差值，再取中位數與最小–最大值。

![閒置記憶體與下一次回覆時間](idle_tradeoff.png)

PSS 來自 WSL2 Ubuntu 端每個容器的 containerd shim 與其後代在 /proc 的 smaps_rollup。共享記憶體依比例計入。A 組每次取樣都確認該容器和 shim 已消失，因此 0 代表這個程序樹不存在。整台主機的 cache、Docker 共用程序與核心記憶體均未納入。取樣只捕捉 1 秒與 4 秒兩個時間點，測試採串行，沒有同時開多個 session 或施加記憶體壓力，無法直接換算可部署的 session 數量。

第二輪量連續呼叫的總時間，這輪量短暫空檔內的記憶體與空檔後的回覆延遲。資料適用於單一 session 與固定 CPU Python 任務。跨 session 隔離、保留期限、模型等待時間及 checkpoint/restore 是不同問題。

原始資料見 [trials.jsonl](trials.jsonl)、[meta.json](meta.json)、[completion.json](completion.json) 與 [metrics.json](metrics.json)。
