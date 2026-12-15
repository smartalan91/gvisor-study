# gVisor 在 AI / LLM 的應用：狀態

最後更新：2026-12-16

## 可以引用的結論

第一輪實驗完成。主要來源是 [`results/2026-12-06-round1/summary.md`](results/2026-12-06-round1/summary.md)，精確數字在同目錄的 [`summary.csv`](results/2026-12-06-round1/summary.csv)。以下是本機單次實驗時段的描述性結果，不推廣為所有 agent 的效能。

環境：本組員的 Ubuntu 24.04.3 on WSL2、kernel 6.18.58.1、Intel i5-13500H、Docker Engine 29.1.3、runsc release-20261130.0。正式比較全部在 WSL networkingMode=none 執行，三種 runtime 使用同一 image ID，限制 2 CPU / 2 GiB / 64 PID，BLAS 固定 1 thread。與 benchmark 組員的機器不同，KVM 屬於巢狀虛擬化，不能直接混合兩邊的絕對數字。

| 完整容器任務時間，中位數 | runc | gVisor systrap | gVisor KVM |
|---|---|---|---|
| Python 啟動 | 0.974 s | 1.062 s | 1.048 s |
| import numpy / pandas | 1.945 s | 2.599 s | 2.603 s |
| CSV 分析 | 2.070 s | 2.685 s | 2.753 s |
| 矩陣工作負載 | 3.115 s | 3.656 s | 3.708 s |
| 完整任務：import + CSV + 矩陣 | 3.093 s | 3.643 s | 3.809 s |

- 每項、每個 runtime 正式量 20 次，另各有一次不計入的試跑。300/300 筆正式任務通過正確性檢查。保存了 min–max 範圍，未控制 Windows 背景負載或 CPU 頻率，不能用中位數宣稱統計顯著差異。
- 完整任務中位數，systrap 是 runc 的 1.18 倍，KVM 是 1.23 倍。這裡不含 LLM 回應、image 下載或套件安裝時間。
- Python 內的 import 階段，中位數為 0.862 / 1.395 / 1.399 s；兩種 gVisor 約為 runc 的 1.62 倍。獨立 CSV 任務的讀檔加聚合階段為 0.0398 / 0.0560 / 0.1511 s；矩陣階段為 1.014 / 0.977 / 1.076 s。來源同上。矩陣階段含 NumPy 輸出陣列配置；不等於 benchmark 的純 C 運算測試。不同任務的中位數不能直接相減，完整任務與矩陣任務的時間範圍亦有重疊。
- 權限行為：三種 runtime 都能讀到明確傳入的假 token、修改可寫 fixture、透過開放的測試網路傳送訊息；不傳 token、唯讀掛載、關閉網路時，對應存取未成功。這些是設定各自的效果，不能全部歸因於 gVisor，也不是 prompt injection 或 container escape 測試。
- 18 項權限對照、6 項逾時 / 輸出超量清理檢查、1 項接收器訊息核對共 25/25 通過。原始資料在 [`records.jsonl`](results/2026-12-06-round1/records.jsonl) 與 [`raw/`](results/2026-12-06-round1/raw/)。
- [`verification.json`](results/2026-12-06-round1/verification.json) 記錄由 AI 執行的資料核對：300 筆正式資料、15 筆試跑、342 份 raw 證據與 39 列統計，以及 16 個量測來源檔案的 SHA-256。量測對應 commit `5b26be5`，開始時工作樹乾淨。組員尚未獨立重跑。
- 原 WSL 設定下，systrap 的 Docker 錯誤為 out of memory，debug log 的實際原因是 seccomp notify rules 的 device or resource busy；切換 none 後 preflight 成功。診斷在 [`results/2026-12-06-preflight/`](results/2026-12-06-preflight/)。完成後已移除本次暫建的 .wslconfig，回到原先 Seccomp_filters=1，並確認 Linux 對外 HTTP 200，見 [`restoration.json`](results/2026-12-06-round1/restoration.json)。

應用背景可引用 [Google ADK 官方範例](https://developers.googleblog.com/build-zero-trust-ai-agents-with-googles-agent-development-kit/) 與 [gVisor Security Model](https://gvisor.dev/docs/architecture_guide/security/)。檔案掛載的組內既有結果仍引用 [`../security/README.md`](../security/README.md)，本次是 Python runner 整合驗證。

第二輪完成同一 session 重用實驗。每個 runtime／設定各量 6 個 session，每個 session 做 10 次相同 CSV 摘要，共 360 次呼叫，營收與筆數均符合預期。10 次總時間中位數依序為「每次新建容器與 Python／重用容器、每次新開 Python／同時重用容器與 Python」：

- runc：16.17／8.45／1.72 s。重用兩者相對於每次重建，配對省時比例中位數為 89.3%。
- gVisor systrap：20.48／11.48／2.24 s。重用兩者相對於每次重建，配對省時比例中位數為 89.4%。
- systrap 第 2–10 次 call 中，重用容器但每次新開 Python 的 import 階段約 702 ms，長駐 Python 約 0.006 ms。A→B 與 B→C 的同輪總耗時差中位數分別為 9.11 s、9.06 s；B→C 同時改變程序啟動、通訊與已載入模組的重用，無法將整段差距歸因於 import。

來源：[第二輪報告](results/2026-12-06-session-reuse/summary.md)、[逐筆呼叫資料](results/2026-12-06-session-reuse/sessions.jsonl)與[累積時間圖](results/2026-12-06-session-reuse/cumulative.png)。本輪只測同一 session 的工具環境重用，未測跨使用者隔離、閒置記憶體、LLM 輸出或 checkpoint/restore。

第三輪完成 5 秒空檔的記憶體與回覆時間比較。以「關閉容器／只保留容器／保留容器與 Python」排序，systrap 的第 4 秒容器程序 PSS 中位數為 **0／89.0／189.2 MiB**，下一次回覆為 **2867.6／1608.7／70.4 ms**。runc 的對應數值為 **0／26.9／83.1 MiB** 與 **2029.5／1103.1／46.6 ms**。systrap 從只保留容器到連 Python 一起保留，同輪差值中位數為 **多 100.2 MiB、少等 1534.0 ms**，六輪均觀察到此方向。36 組共 72 次工具答案與 72 筆空檔取樣均通過核對。

PSS 量的是 WSL2 Ubuntu 端單一容器的 shim 與後代程序；0 代表該樹已移除。沒有計入主機共用程序、快取與核心記憶體。這是在同一 session、固定任務和 5 秒間隔下的結果。見[第三輪報告](results/2026-12-06-idle-tradeoff/summary.md)與[取捨圖](results/2026-12-06-idle-tradeoff/idle_tradeoff.png)。

第四輪把重用比較擴到 1、4、8 個獨立 systrap session。空檔 5 秒後同批送出工具請求，每條件 6 批，正式 36 批，兩波共 312 次回答均正確。8 個 session 時，只保留容器的第 3 秒合計 PSS 為 **320.0 MiB**，第二波整批完成中位數 **2856.3 ms**。同時保留容器與 Python 時，對應為 **790.8 MiB／190.8 ms**。逐輪配對差中位數是多 **470.6 MiB**、整批少等 **2669.8 ms**。1 個長駐 Python session 的 188.1 MiB 直接乘 8 會得到約 1505 MiB，本機 8 個 session 同時保留時實測為 790.8 MiB。量測範圍為單台 WSL2、短空檔與一波固定 CSV 請求，尚未找出負載飽和點。見[第四輪報告](results/2026-12-06-concurrent-verified/summary.md)與[併發比較圖](results/2026-12-06-concurrent-verified/concurrent_sessions.png)。

第五輪完成 **閒置回收期限**對照，固定 4 個 systrap session、2 秒和 8 秒兩種空檔，比較持續保留、4 秒期限、立即釋放。正式 36 批共 288 次回答皆正確。在 2 秒空檔中，第二波整批完成時間中位數依序為 **126.1／135.0／3082.5 ms**，4 秒期限組 6/6 批沿用原容器和 Python。在 8 秒空檔中，對應 **120.7／3186.5／3183.6 ms**。第 6.25 秒只剩持續保留組有受測容器程序 PSS（**449.8 MiB**），另外兩組的舊容器程序樹均已退出。這是固定空檔的策略驗證，未估計真實流量下的最佳期限。見[第五輪報告](results/2026-12-06-idle-timeout-policy/summary.md)與[策略比較圖](results/2026-12-06-idle-timeout-policy/idle_timeout_policy.png)。

第六輪完成跨容器接續對照。固定 systrap、兩個不同 session、8 秒空檔及 4 秒後回收。18 批共 36 個兩步任務中，保留原容器 **12/12** 成功（第二步中位數 **613.8 ms**），重建且沒有保存 JSON **0/12**（全部正確回報資料缺失），重建並掛回 session JSON **12/12** 成功（**1482.3 ms**，包含新建容器與 docker exec）。保存組的 JSON 為 133 bytes，重建後讀取的檔案雜湊一致，帶其他 session 識別的請求均被應用程式拒絕。來源：[第六輪報告](results/2026-12-06-stateful-agent/summary.md)與[成功率和回覆時間圖](results/2026-12-06-stateful-agent/stateful_agent.png)。

另完成**本機 Qwen 工具 demo**：模型在容器外，依序選擇 `summarize_csv` 和 `rank_regions`。原容器退出後，由不同的容器 ID 讀取同一份 JSON，得到正確地區與營收。這是一個限定兩個工具的路由示範，模型推論時間獨立記錄。來源：[原始模型與工具紀錄](results/2026-12-06-stateful-agent/local_model_demo.json)。

## 進行中

- 本輪實驗 A（效能與正確性）、B（工具權限）均已完成，執行步驟與限制在 [`README.md`](README.md)。
- 2026-12-06：組員要求透過新分支 `ai-llm/experiments-round1` 推送並合併至 main；本輪整合包含實驗程式、正式結果、圖表與 AI 使用紀錄。
- 12/8 口頭報告的講稿與投影片已整理入庫。講稿涵蓋騰訊案例、六輪效能與 Sandbox 管理實驗、Qwen demo 和十題備用問答。[上台講稿](presentation/2026-12-08.md)、[PowerPoint 投影片](presentation/AI%20LLM.pptx)
- 12/24 的 AI／LLM demo 配音版素材為 104 秒、1080p，前 12 秒說明 AI Agent 的工具呼叫、閒置容器回收與任務接續的關係。接著以 92 秒 Ubuntu（WSL2）終端機螢幕錄影展示 Qwen 選工具、gVisor systrap 執行、回收後接續與第六輪正式對照。已核對前後容器 ID、JSON SHA-256 和排名結果。組員將自行配音，待全組剪入合輯。[含片頭錄影](presentation/2026-12-24-qwen-demo-with-intro.mp4) · [六段時間碼旁白稿](presentation/2026-12-24-qwen-demo-voiceover.md) · [原短版](presentation/2026-12-24-qwen-demo.mp4)
- 選做但未執行：離線 pip 安裝、checkpoint/restore、GPU / 模型推論。
- 初次 smoke run 因 runner 大量輸出時的清理順序錯誤而中止；保留 [`NOTES.md`](results/2026-12-06-kvm-smoke/NOTES.md)。修正後的實測檢查在 [`results/2026-12-06-runner-fix/`](results/2026-12-06-runner-fix/)，不把試跑當正式效能資料。

## 需要其他子題提供

請負責組員在群組通知對方；以下尚未取得其他組員承諾。

- `benchmark/`：本子題已自行完成首輪，無需替我們補做才能報告。可考慮在你們的環境重跑提供的 workload 作跨環境驗證；請協調引用方式，不混用兩台機器的數字。本子題未修改你們的量測程式。
- `security/`：請協調報告，掛載隔離引用你們的既有結果；ai-llm 聚焦 Python 工具與權限設定，不重做 CVE、CAP_SYSLOG 或 host system call 統計。
- `roadmap/`：請協調 agent session / checkpoint 的介紹範圍；由你們講上游進展，這裡講實測應用與邊界。
- `improvements/`：回覆 [`STATUS.md`](../improvements/STATUS.md) 的需求，可提供第四輪 1–8 個 systrap session 所占 PSS 和回覆時間，作為小規模併發的應用證據。尚未測高密度飽和點、GPU、nvproxy 或 io_uring。

## 可以提供給其他子題

- 結果與限制：[`results/2026-12-06-round1/summary.md`](results/2026-12-06-round1/summary.md)。
- 投影片可用的 PNG / SVG：[`完整任務圖`](results/2026-12-06-round1/figures/wall_time.png)、[`階段時間圖`](results/2026-12-06-round1/figures/phases.png)，SVG 在同目錄。圖已目視檢查。
- 可重跑的 image 定義、[`workload.py`](image/workload.py)、固定資料生成器、[`experiment.py`](run/experiment.py)、量測與報告工具，步驟見 [`README.md`](README.md)。
- 逐筆 raw 證據、版本、image ID、來源 hash、驗證與還原紀錄皆在正式結果資料夾。
- roadmap / improvements 可引用第三輪的短空檔記憶體與回覆時間取捨。資料來自一個已跑過 Python 分析工具的 session，不能直接推算多個 session 的部署密度。
- roadmap 可接第六輪的業務 JSON 接續案例，區分應用資料的保存與整個 sandbox 的 checkpoint/restore。六輪研究問題與架構圖集中於 [README.md](README.md#研究架構)。
- 建議敘事：roadmap 的隔離原理 → benchmark 的底層成本 → ai-llm 的完整工具任務 → security 的邊界 → improvements 的改進依據。實際順序待全組協調。
