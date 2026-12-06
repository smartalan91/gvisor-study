# gVisor 執行 AI agent 的 Python 工具

## 研究架構

本子題用同一份合成銷售資料與固定工具，研究 AI agent 從呼叫工具、重用環境到容器回收後接續任務的過程。LLM 在容器外選擇工具，控制程式核對工具名稱並分派給 gVisor。需要跨容器接續時，控制程式只掛載該 session 的業務資料目錄。正式量測使用固定呼叫序列，模型走同一條工具路徑做獨立 demo。

```mermaid
flowchart LR
    U[使用者的銷售分析任務] --> M[本機 LLM 選擇工具]
    M --> R[控制程式驗證並分派工具]
    F[固定呼叫序列] --> R
    R --> G[gVisor systrap 容器]
    G --> A[分析 CSV 並寫入 JSON]
    A --> S[該 session 的 JSON]
    S --> B[原容器或重建容器讀回 JSON]
    B --> O[營收最高的地區]
```

| 研究問題 | 實驗證據 |
|---|---|
| 一次 Python 工具的成本與限制是什麼？ | [首輪效能與權限比較](results/2026-12-06-round1/summary.md) |
| 同一環境重用能省下什麼？ | [容器與 Python 的重用對照](results/2026-12-06-session-reuse/summary.md) |
| 短空檔中保留環境要用多少記憶體？多人同時請求時呢？ | [單 session 取捨](results/2026-12-06-idle-tradeoff/summary.md)、[1／4／8 session 併發](results/2026-12-06-concurrent-verified/summary.md) |
| 何時回收？ | [2 秒與 8 秒空檔的回收策略](results/2026-12-06-idle-timeout-policy/summary.md) |
| 回收後如何接續多步任務？ | [兩步任務接續比較和本機 LLM 工具 demo](results/2026-12-06-stateful-agent/summary.md) |

本子題研究固定 Python 工具在 runc 與 gVisor 下的正確性、效能與權限邊界。情境是 agent 為使用者分析 CSV：LLM 產生程式，runner 執行程式，再把 stdout、stderr 與結果送回 agent。正式量測使用保存的固定程式與合成資料，不呼叫模型 API。

第一輪已完成：[結果報告與圖表](results/2026-12-06-round1/summary.md)。300/300 筆正式任務通過正確性檢查，完整任務中位數為 runc 3.093 s、systrap 3.643 s、KVM 3.809 s；本機條件與限制見報告，不推廣為所有 agent 的效能。

LLM 與模型 API key 留在 sandbox 外，只傳入任務所需的程式和資料。gVisor 的角色是增加執行隔離；掛載、網路、資源額度與應用層授權仍需另外配置。[Google ADK 應用案例](https://developers.googleblog.com/build-zero-trust-ai-agents-with-googles-agent-development-kit/)、[gVisor Security Model](https://gvisor.dev/docs/architecture_guide/security/)。

## 實驗 A：代表性工作負載

| 任務 | 固定內容 | 正確性檢查 |
|---|---|---|
| startup | Python 啟動並輸出 JSON；含 runner 固定的標準函式庫 import | exit code、JSON 格式 |
| import | import numpy 2.2.6、pandas 2.2.3 | exit code、版本紀錄 |
| csv | import 後，讀取 100,000 筆合成銷售資料並依 region 聚合營收 | 與 Python 整數運算產生的固定答案完全相同 |
| matrix | import 後，768×768 float64 矩陣乘法 30 次，BLAS 1 thread | 最終各元素為 1536，絕對誤差 ≤ 1e-9 |
| full | 同一 Python 程序依序 import、CSV 分析與矩陣運算 | 同上 |

各 runtime 使用相同 image ID，每個容器限制 2 CPU、2 GiB 與 64 PID，以 UID/GID 65534 執行、移除 capabilities、設定 no-new-privileges、唯讀 rootfs 與限量 tmpfs。每種工作負載先各試跑一次，再交替 runtime 的順序，各量 20 次。image 預先建好，容器量測時不連外。

記錄兩種時間：host 端從啟動 Docker CLI 到 `docker run --rm` 結束的總時間，以及 Python 內的 import、CSV、matrix 階段時間。新容器不等於冷磁碟 cache；不清 host page cache，也不把不同任務的中位數相減。CSV 階段包含讀檔及聚合；matrix 階段不含輸入配置與驗證。

matrix 計時包含 NumPy 輸出陣列的配置，不能當作只測算術指令的 benchmark。獨立量測的完整任務與矩陣任務有時間變異，中位數大小不構成可相減的階段成本。

## 實驗 B：工具權限與 runner 清理

固定 probe 程式，逐次只改一項權限，比較是否可讀到明確傳入的假 token、修改專用 fixture、連到 Docker internal network 上的接收器。唯讀與可寫掛載使用同一 UID、同一個 mode 666 的測試檔案；接收器沒有公開 host port，網路開放組先跑作為正向控制。

這是 Python 工具的整合驗證。掛載的既有隔離結果引用 [security/README.md](../security/README.md)，不算新的 container escape 發現。假 token 是 `SYNTHETIC_TOKEN_NOT_A_SECRET`，不讀取主機真實憑證。正常的工具輸出仍需要應用層判斷，不能把 sandbox 當成 prompt injection 偵測器。

runner 另外實測兩項錯誤路徑：超時的工具與大量輸出的工具。stdout/stderr 合計上限預設 64 KiB，測試時使用 8 KiB；超時或超量時先停止附接的 Docker client、關閉 pipe，再明確移除具唯一名稱的容器，最後檢查沒有殘留。此順序是試跑時發現大量輸出會阻塞清理後修正的。

## 執行環境與重現

這台電腦使用 Ubuntu 24.04.3 on WSL2，與 benchmark 組員的 `vt-gvisor` 環境不同。`setup_env.sh` 在指定的 Linux 環境安裝 Ubuntu 套件 Docker Engine，並下載及檢查 runsc release-20261130.0 的 SHA-512。檔案放在 `/var/lib/gvisor-ai-llm`。原有 Windows Docker Desktop 設定不變更。

專用 Docker daemon 使用 `/var/run/ai-llm-docker.sock`、獨立 data-root 與 `ai-llm0` bridge，不修改 `/etc/docker/daemon.json`。不要對既有其他環境直接執行安裝腳本；先檢查套件與網段是否衝突。scripts 預設測試環境 Ubuntu 與 repo 的 Windows 所在路徑。

```powershell
# 初次環境建置；需要允許 WSL 與 Linux 管理操作。
wsl -d Ubuntu -u root -- bash /mnt/c/Users/annys/Project/gvisor-study/ai-llm/run/setup_env.sh
wsl -d Ubuntu -u root -- bash /mnt/c/Users/annys/Project/gvisor-study/ai-llm/run/start_daemon.sh
wsl -d Ubuntu -u root -- bash /mnt/c/Users/annys/Project/gvisor-study/ai-llm/run/build_image.sh

# 不改 WSL 設定的檢查；使用新名稱避免覆寫舊資料。
.\ai-llm\run\measure.ps1 -Name preflight-new -Only preflight -Runtimes runc,runsc,runsc-kvm

# 在已可執行的 runtime 上重跑，預設每項 20 次。
.\ai-llm\run\measure.ps1 -Name round-new -Runtimes runc,runsc-kvm

# 需要重啟所有 WSL、暫時關閉 WSL 對外網路，應先確認可中斷 WSL 工作。
# 目前腳本只支援原本不存在 .wslconfig 的情況，會在 finally 還原。
.\ai-llm\run\measure_wsl_none.ps1 -Name systrap-round-new

# 產生圖表與報告，需要安裝 matplotlib。
python ai-llm/run/report.py ai-llm/results/<round-name>

# 核對筆數、raw 證據、已知答案、統計及量測來源 hash。
python ai-llm/run/verify_results.py ai-llm/results/<round-name>
```

量測與 fixtures 在 Linux ext4 的 `/var/lib/gvisor-ai-llm/results/`，結束後（包括失敗）複製至本子題的 `results/`。每次保存逐筆 JSONL、raw stdout/stderr、實際命令、版本、image ID 與程式 SHA-256。正式比較必須在同一次量測環境完成，不能混用切換 WSL 設定前後的數字。

WSL 原有 seccomp filter 會讓這次 systrap preflight 回報 `out of memory`；runsc debug log 顯示 `failed to install seccomp notify rules: device or resource busy`。診斷在 [preflight](results/2026-12-06-preflight/)。KVM platform 可啟動，但屬於巢狀虛擬化，不能當裸機效能。

## 與全組的銜接

- roadmap：引用既有 Sentry、platform 架構，這裡用實際 Python 任務說明其應用。
- benchmark：提供 [workload.py](image/workload.py)、固定套件與資料生成器，供對方自行整合；本子題沒有修改他們的量測工具，也不混合不同機器的數字。
- security：引用掛載與 Sentry 的既有證據，本子題增加工具 runner 的整合驗證。
- improvements：可用逐階段時間選擇後續改善項目；本實驗沒有測 io_uring、GPU、checkpoint/restore 或模型推論。

最新結果與未完成事項見 [STATUS.md](STATUS.md)，AI 分工與待人工驗證的項目見 [AI_USAGE.md](AI_USAGE.md)。

## 實驗 C：同一 session 的多次工具呼叫

首輪以單次工具呼叫為主。第二輪比較同一個 session 連續處理 10 次 CSV 摘要時，重用容器與 Python 程序各有多少影響。沿用首輪的 image、資料、套件、資源限制及無網路設定，主要比較 runc 和 gVisor systrap。

第二輪已完成，可直接使用 [結果報告](results/2026-12-06-session-reuse/summary.md)與[累積耗時圖](results/2026-12-06-session-reuse/cumulative.png)。

| 組別 | 容器 | Python 程序 |
|---|---|---|
| A | 每次新建 | 每次新建 |
| B | 同一 session 重用 | 每次新建 |
| C | 同一 session 重用 | 同一程序保留已載入的套件 |

三組使用相同的 stdin/stdout 請求格式。每次都重新讀取 100,000 筆 CSV 資料，計算並核對營收。A 與 B 走相同的子程序執行路徑，可用於觀察少建立容器的效果。B 與 C 的比較包含啟動子程序、程序間通訊和保留已載入的套件等差異。另記錄第一次與後續 import 時間，方便看出套件初始化是否重複發生。

正式量測以 session 為比較單位，每輪包含兩種 runtime × 三種做法，輪換各組順序。主要指標為 10 次完整工具呼叫的總時間，從首個容器啟動前到最後一個 Docker client 結束。另記錄收到第 1、2、5、10 個答案時的累積時間。

```powershell
# 首輪 image 已建好時，使用新的結果名稱重跑。這會暫時切換 WSL 網路並重啟 WSL。
.\ai-llm\run\measure_session_wsl.ps1 -Name session-reuse-new -Blocks 6
python ai-llm/run/report_sessions.py ai-llm/results/session-reuse-new
```

實驗限定同一 session、固定工具與固定資料。長駐程序會保留狀態，跨使用者隔離、閒置記憶體成本與 checkpoint/restore 需要各自量測。

## 實驗 D：短暫空檔的記憶體與回覆延遲

每組先執行一次相同的 CSV 任務，等 5 秒，再提交第二次請求。沿用實驗 C 的三種策略，分別在空檔第 1 秒與第 4 秒量 WSL2 Ubuntu 端每個容器的 containerd shim 與後代程序的 PSS，並量第二次請求到答案的時間。重建組的延遲含建立新容器及啟動 Python。記憶體 0 代表當下沒有該容器的程序樹，共用 Docker 程序與主機快取未計入。程序樹辨識沿用組內 [benchmark](../benchmark/run/bench.py) 的程序清單做法。

[第三輪報告](results/2026-12-06-idle-tradeoff/summary.md)與[可放進投影片的取捨圖](results/2026-12-06-idle-tradeoff/idle_tradeoff.png)。

```powershell
.\ai-llm\run\measure_session_wsl.ps1 -Name idle-tradeoff-new -Experiment idle_tradeoff -Blocks 6
python ai-llm/run/report_idle.py ai-llm/results/idle-tradeoff-new
```

本輪測單一 session 的短暫空檔。每個條件 6 次，檢查記憶體與回覆延遲的取捨。長時間空檔、多租戶併發、記憶體壓力及模型回應需要獨立量測。

## 實驗 E：多個 session 同一波呼叫

把實驗 D 的保留策略放到 **1、4、8 個獨立 systrap 容器**同時執行的情境。每批執行兩波相同的 CSV 請求，收到第一波最後一個答案後開始等待 5 秒。在空檔第 3 秒讀取各容器程序樹的 PSS，合計前核對 PID 不重複。所有 session 從共同的時間點放行第二波請求，記錄每個答案的正確性、一般回覆時間與整批最後回覆的耗時。

```powershell
.\ai-llm\run\measure_session_wsl.ps1 -Name concurrent-sessions-new -Experiment concurrent_sessions -Blocks 6
python ai-llm/run/report_concurrent.py ai-llm/results/concurrent-sessions-new
```

每種 session 數與策略各量 6 批。這個短波段用來檢查併發時的延遲與記憶體取捨。長時間持續流量與更高併發仍要各自測試。

[第四輪報告與原始資料](results/2026-12-06-concurrent-verified/summary.md) · [投影片用併發比較圖](results/2026-12-06-concurrent-verified/concurrent_sessions.png)

## 實驗 F：工具 session 的閒置回收期限

使用 4 個獨立的 systrap 容器。各組先執行同一波 CSV 工具請求，從最後一個答案開始等待 2 秒或 8 秒，再一起送出下一波。對照三種策略：保留容器與 Python、空等 4 秒後釋放容器、第一波結束後立即釋放。釋放後在第二波請求抵達才重建容器，新建時間計入第二波回覆。

在空檔第 1.25 秒取樣各容器的主機端程序 PSS，8 秒空檔另外在第 6.25 秒取樣。每個條件 6 批，兩波都核對給定答案。4 秒只是介於兩種固定空檔的測試值，與實際請求分布是否相符需要另外量測。

```powershell
.\ai-llm\run\measure_session_wsl.ps1 -Name idle-timeout-new -Experiment idle_timeout_policy -Blocks 6
python ai-llm/run/report_timeout_policy.py ai-llm/results/idle-timeout-new
```

[第五輪報告與原始資料](results/2026-12-06-idle-timeout-policy/summary.md) · [投影片用策略比較圖](results/2026-12-06-idle-timeout-policy/idle_timeout_policy.png)

## 實驗 G：回收容器後接續工作

交錯執行兩個 session。各自先從固定 CSV 分析出所負責地區的營收並寫成 JSON，8 秒後另一個工具讀取 JSON、找營收最高的地區。對照保留原容器、回收並丟失容器內的中間結果、回收並在新容器掛回該 session 的 JSON。每種策略 6 批，回收組在第 4 秒開始關閉，第二步回覆包含重新建立容器的成本。驗證答案、容器 ID、JSON 雜湊和錯誤的 session 識別。

獨立 demo 使用 [Qwen2.5-0.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF) 和 [llama.cpp b12977](https://github.com/ggml-org/llama.cpp/releases/tag/b12977)，重現模型選擇兩個工具、舊容器退出與新容器從 JSON 接續。實測固定工具的延遲不含模型推論。模型用限制文法從兩個工具名稱選擇，主機端驗證後才執行。保存的是業務 JSON，程序本身會重新啟動。

```powershell
# 初次要跑本機模型 demo 時，先在有網路的 WSL 中驗證並下載上游套件及權重。
# 如 repo 不在這個位置，將路徑改成 wslpath 對應的專案路徑。
wsl -d Ubuntu -u root -- bash /mnt/c/Users/annys/Project/gvisor-study/ai-llm/run/setup_local_model.sh
.\ai-llm\run\measure_session_wsl.ps1 -Name stateful-agent-new -Experiment stateful_agent -Blocks 6
python ai-llm/run/report_stateful.py ai-llm/results/stateful-agent-new
```

上述操作沿用之前的實驗 image。模型套件及權重存在 Linux 專用目錄，Git 只保留重現腳本及結果。PPT 可用回收策略說明延遲與記憶體的取捨，再用兩步任務的成功率與 demo 說明回收後如何接續。
