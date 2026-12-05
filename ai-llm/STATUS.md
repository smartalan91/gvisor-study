# gVisor 在 AI / LLM 的應用：狀態

最後更新：2026-12-06

## 可以引用的結論

- 文件查核：Google 的 [ADK 官方應用範例](https://developers.googleblog.com/build-zero-trust-ai-agents-with-googles-agent-development-kit/) 使用 gVisor 執行 agent 動態生成的 Python，另外設定網路、資源與掛載限制。這是應用案例，不是本組的實驗結果，也不代表這些限制都是 gVisor 自動提供。
- gVisor 的 [Security Model](https://gvisor.dev/docs/architecture_guide/security/) 將重點放在縮小不受信任程式接觸 host System API 的範圍；sandbox 不能取代整體應用架構的安全設計。不能從中推論 gVisor 能判斷 prompt injection 或避免所有資料外洩。
- 組內既有證據：[`../security/STATUS.md`](../security/STATUS.md) 與 [`../security/README.md`](../security/README.md) 記錄可寫 bind mount 在 runc 與 gVisor 都能被修改。這是使用者授權的存取，不能當成 container escape。
- 組內效能數字請引用 [`../benchmark/STATUS.md`](../benchmark/STATUS.md) 及其原始來源。既有矩陣運算、system call、I/O 結果只能作為設計實驗的線索，不能直接推論 Python agent 或 GPU inference 的效能。
- 已實際開始實驗；正式結果尚未產出。初始環境 preflight 的診斷在 [`results/2026-12-06-preflight/`](results/2026-12-06-preflight/)。原 WSL 設定下 runc、gVisor KVM 可啟動，systrap 失敗，debug log 顯示 seccomp notify rules 的 device or resource busy。

## 進行中

- 組員已同意進行實驗 A、B，並允許暫時切換 WSL 網路為 none、完成後還原。程式與重現步驟見 [`README.md`](README.md)。正式量測前正在驗證大量輸出與逾時的容器清理路徑；初次試跑因 runner 清理順序錯誤未完成，不引用為正式結果。

### 建議主軸：用 gVisor 執行 LLM 生成的 Python 工具

建議介紹 agent 的工具執行流程：使用者任務 → LLM 產生 Python → sandbox runner → gVisor sandbox → stdout / stderr / 結果回到 agent。LLM 與模型 API key 留在 sandbox 外，只傳入該任務需要的程式與資料。

研究問題：一次代表性的 Python 工具執行付出多少隔離成本？哪些存取仍需透過掛載、網路、資源限制與應用層授權控制？

這次以 CPU Python 工具為主。模型 serving、GPU 支援及 checkpoint/restore 可列延伸方向；現有實驗尚不能回答這些問題。

### 實驗 A：Python agent 工作負載的效能與正確性（優先）

- 在同一台 Linux 環境，比較 runc 與 gVisor systrap；使用相同 image digest、Python / 套件版本、資料、CPU 與記憶體限制。Kata 與 KVM platform 為選做。
- 固定一份資料分析程式與具已知答案的 CSV，代表 agent 的工具呼叫。程式可先由 LLM 生成再人工審閱、保存；正式量測不重抽程式，不把模型回應時間、API 費用與網路下載混進 runtime 比較。
- 任務分層：Python 啟動與結束、import 預先安裝的 numpy / pandas、讀取 CSV 並產生摘要、numpy 矩陣計算。各工作負載獨立執行，並另量完整任務；不把幾個中位數直接相減當成各階段成本。
- 記錄 host 端從啟動到完成的總時間，以及程式內各階段時間；保存 stdout、stderr、exit code，對摘要核對已知答案，浮點輸出使用事先訂定的容許誤差。
- 每組先做不計入的試跑，再交替 runtime 順序，各跑 20 次；報告中位數與範圍、正確完成的次數。先用少量試跑決定資料規模，正式比較固定規模。
- image 在量測前建好，套件預先安裝。這裡的「冷啟動」指新容器，不代表 host page cache 已清空。
- 可選：另外測 `pip install --no-index --find-links=/wheels`，鎖定版本、wheel 與 hash，所有相依套件都預先放入離線 wheelhouse。每次在新環境安裝，將環境準備成本與已準備好的執行成本分開記錄。
- **未驗證假說**：import、檔案操作與環境準備可能比純運算更受影響。應以量測確認，不能從 micro-benchmark 倍數直接預測整體任務。

### 實驗 B：agent 工具的權限邊界（優先）

- 以固定 Python 程式模擬模型產生不合預期的工具呼叫，不把模型是否接受 prompt injection 當成這次的量測目標。
- 使用合成 CSV、假 token 與測試輸出目錄，不傳入真實 API key。正常任務應讀取輸入並產出指定摘要。
- 固定 runc / runsc，各比較兩套設定：限制設定（輸入唯讀、專用輸出目錄、無網路、不傳 token）與刻意授權設定（僅對測試目錄開放寫入、傳入假 token、允許連到測試接收器）。每次比較只調整一項權限，避免混淆原因。
- 檢查能否讀到假 token、能否修改測試輸入、能否把固定測試訊息傳給接收器。接收器只放在本機測試網路，開放組先確認連線成功，再比較無網路組，避免把網路故障誤判成防護效果。
- 已有的未掛載 / 唯讀 / 可寫檔案結果直接引用 security；若需要在 Python runner 裡重現，只算整合驗證，不宣稱是新的隔離發現。
- **未驗證預期**：主動傳入的假 token 仍可被程式讀取，開放的網路仍可被使用。網路與掛載的限制應歸因於各自設定，不能寫成「gVisor 自動擋資料外洩」。兩個 runtime 結果相同也有研究價值。
- runner 應設定 CPU、記憶體、PID、輸出量及執行時間上限。逾時後由 runner 明確停止並移除具唯一名稱的測試容器，確認沒有殘留；只停止 `docker run` client 不足以保證容器已停止。
- 這個實驗驗證特定工具設定下的行為，不能證明能抵禦 container escape 或所有 prompt injection。

### 選做：同一 session 重用 sandbox

比較每個工具呼叫都建立新容器，與同一 session 在既有容器內執行 10 次工具的總時間。固定相同任務，將首次 import 與後續執行分開記錄。重用只限同一 session，不把跨使用者環境混用；此實驗不等於 checkpoint/restore，也不證明跨 session 的隔離。

### 報告與 demo 提案

- 12/8：約 2 分鐘，介紹工具執行情境、實驗 A 的比較設計、實驗 B 的權限邊界；屆時若尚未完成量測，明確標示實驗規劃。
- 12/24：可用約 45–60 秒示範正常 CSV 摘要，以及受限 / 刻意授權設定下的一個工具行為，再呈現實測時間；全組影片仍需控制在 5 分鐘內。
- 建議接法：roadmap 介紹原理與方向 → benchmark 解釋底層成本 → ai-llm 驗證具體任務 → security 說明隔離邊界 → improvements 提出改進。實際順序待全組協調；roadmap 現有講稿已談 agent session，ai-llm 避免重講公告。

## 需要其他子題提供

以下為待協調請求，尚未取得其他組員承諾。請負責組員在群組通知對方。

- `benchmark/`：回覆你們 STATUS 的提問，建議新增 Python 啟動、numpy / pandas import、CSV 摘要與離線 pip 安裝工作負載。請確認是否願意在原量測環境跑，及如何分工；ai-llm 提供任務規格與正確性檢查，benchmark 提供執行與記錄介面。12/8 前確認範圍，建議 12/20 前完成結果。未取得同意前不修改你們的程式。
- `security/`：希望引用可寫掛載的結果與 Sentry 追蹤圖，請確認引用方式及報告分工；ai-llm 聚焦工具整合，不重做 CVE、CAP_SYSLOG 或 host system call 統計。
- `roadmap/`：請協調 agent session、checkpoint/restore 的介紹範圍，建議由你們講上游進展，ai-llm 講 Python 任務與應用限制。
- `improvements/`：本次 checkout 尚無此資料夾與 STATUS，尚無法確認既有方案。希望後續以實測 import / I/O 成本與任務失敗紀錄作為改進依據；不預先宣稱 AI 工作負載一定需要 io_uring。

## 可以提供給其他子題

- 本檔的工作負載與實驗設計提案，可供 benchmark 排程、security 協調及全組報告串接。
- 外部應用案例：[Google ADK 範例](https://developers.googleblog.com/build-zero-trust-ai-agents-with-googles-agent-development-kit/)；其程式碼需另行審閱，尤其不能把讀取容器內 `/etc/passwd` 直接當成讀取 host 檔案，也不能假設 host subprocess timeout 已清理容器。
- 已提供固定 image 定義、[`image/workload.py`](image/workload.py)、資料生成器與 [`run/experiment.py`](run/experiment.py)。正式結果及人員重跑驗證尚未完成。
