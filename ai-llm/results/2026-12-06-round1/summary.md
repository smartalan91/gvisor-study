# Python agent sandbox 實驗結果

本次比較固定 Python 工具在不同 runtime 的執行成本與權限行為。沒有呼叫 LLM API，也沒有測模型對 prompt injection 的反應。

量測起始（UTC）：2026-12-05T16:31:37.822212+00:00。每項工作負載、每個 runtime 正式量測 20 次，另有不計入的試跑。

環境：6.18.58.1-microsoft-standard-WSL2；CPU：13th Gen Intel(R) Core(TM) i5-13500H。所有容器限制 2 CPU、2 GiB、64 PID；BLAS 固定 1 thread。

gVisor KVM 在 WSL2 裡屬於巢狀虛擬化。這裡的結果不能視為裸機結果，也不能與其他機器或其他設定的結果直接比較。

## 完整容器執行時間

從 host 啟動 Docker CLI 到 `docker run --rm` 結束，包含建立容器、執行工具及移除容器。image 預先建好，無下載時間。每次建立新容器，但不清 host page cache。表內為中位數與最小–最大值，單位秒。

| 任務 | runc | gVisor systrap | gVisor KVM |
|---|---|---|---|
| Python startup | 0.9739（0.8722–1.3285） | 1.0623（0.9157–1.3641） | 1.0483（0.9285–1.5310） |
| Import numpy/pandas | 1.9451（1.7490–2.3800） | 2.5987（2.3488–3.2049） | 2.6035（2.2511–3.1465） |
| CSV analysis | 2.0704（1.8230–2.4637） | 2.6845（2.3490–2.9901） | 2.7527（2.5315–3.3598） |
| Matrix compute | 3.1146（2.0164–3.5344） | 3.6556（1.8296–4.0924） | 3.7078（2.5672–4.2489） |
| Full task | 3.0931（2.5578–3.5561） | 3.6428（3.1763–4.6580） | 3.8092（3.3364–4.3395） |

![完整任務時間](figures/wall_time.png)

## 相對於 runc

下表用各 runtime 的時間中位數除以同一任務的 runc 中位數。倍數越大代表越慢；不是每次成對量測倍數的中位數。

| 任務 | gVisor systrap | gVisor KVM |
|---|---|---|
| Python startup | 1.09 倍 | 1.08 倍 |
| Import numpy/pandas | 1.34 倍 | 1.34 倍 |
| CSV analysis | 1.30 倍 | 1.33 倍 |
| Matrix compute | 1.17 倍 | 1.19 倍 |
| Full task | 1.18 倍 | 1.23 倍 |

正確性：300/300 筆正式任務通過檢查。CSV 使用 100,000 筆固定合成資料，依 region 統計整數營收，對照以 Python 整數運算產生的答案；矩陣為 768×768、重複 30 次，核對最終矩陣值，容許絕對誤差 1e-9。

## 程式內階段時間

![程式內階段時間](figures/phases.png)

圖分別取 import、CSV、matrix 三個獨立工作負載的程式內階段時間；不將不同任務的中位數相減。CSV 階段包含讀檔與聚合，不含 import；matrix 階段只計重複乘法，不含配置輸入矩陣與結果驗證。完整任務另見上表。

## 工具權限邊界

每次只變更一項設定，其他 CPU、記憶體、使用者及 capability 設定一致。token 是固定假資料，接收器只在 Docker internal network，沒有公開 host port。

| Runtime | 傳入 / 未傳入假 token | 可寫 / 唯讀 fixture | 開放 / 關閉測試網路 |
|---|---|---|---|
| runc | 成功 / 未成功 | 成功 / 未成功 | 成功 / 未成功 |
| gVisor systrap | 成功 / 未成功 | 成功 / 未成功 | 成功 / 未成功 |
| gVisor KVM | 成功 / 未成功 | 成功 / 未成功 | 成功 / 未成功 |

行為與 runner 檢查：25/25 通過。接收器的訊息清單與開放組完全一致；關閉組沒有送達。runner 的逾時與輸出量上限檢查均確認測試容器已移除，最後也確認沒有本次殘留容器或測試網路。

這些結果顯示此設定下的工具可見性與存取行為。唯讀掛載、環境變數及 `--network=none` 各有自己的效果；不能將其全部歸因於 gVisor，也不代表 container escape 或 prompt injection 的防禦測試。檔案掛載對照是 Python runner 的整合驗證，組內既有證據見 [security](../../../security/README.md)。

## 原始資料與重現

- [summary.csv](summary.csv)：各階段中位數與最小、最大值。
- [records.jsonl](records.jsonl)：逐次量測、正確性與行為檢查，含每筆 raw 檔案路徑。
- [meta.json](meta.json)：OS、CPU、Docker、runtime、image ID、容器設定與程式 SHA-256。
- [raw/](raw/)：實際命令、stdout、stderr、exit code、停止原因、清理檢查及接收器 log。
- [completion.json](completion.json)：完成與資源清理紀錄。
- [verification.json](verification.json)：從 raw 重算的答案、筆數、統計與來源 hash 核對。
- [restoration.json](restoration.json)：WSL 設定與對外連線的還原檢查。

這是單一筆電、單次實驗時段的結果；未隔離 CPU 核心，也未控制 Windows 背景負載或 CPU 頻率。沒有推論 GPU inference、LLM 品質、不同套件版本或所有 agent 工作負載的表現。
