# AI 工具使用說明（ai-llm 子題）

## 規劃

- 使用者指定負責 `ai-llm/`，請 Codex 檢視 repo，提出介紹內容、實驗方向及與其他子題的銜接方式。
- Codex 執行 `git pull`（已是最新），閱讀根目錄說明及 benchmark、roadmap、security 的 STATUS、相關說明與報告草稿。
- Codex 查閱 gVisor 官方 Security Model、Google Developers Blog 的 ADK 應用範例，以及 gVisor 網站上的 agent 應用文章，提出 Python 工具執行的效能、正確性與權限邊界實驗。
- 依 repo 的 AGENTS.md 建立本檔與 STATUS.md；文件整理參考 pages:write-page skill，依既有 repo 格式保存於本子題，未建立外部 Page。
- AI 區分了組內既有結果、外部文件與未驗證假說；未執行容器實驗、未產生效能數字，未修改其他子題或根目錄文件。
- 組員已決定：負責 ai-llm 子題並要求評估方向。主軸、實驗範圍、環境、其他組員分工仍待組員確認；尚未有組員審閱、重跑或驗證本次提案的紀錄。

## 實作與量測

- 組員同意依提案實際執行實驗，並明確允許暫時切換 WSL 網路為 none、重啟 WSL，在完成後還原，以進行 systrap 與 KVM 比較。
- Codex 檢查本機，發現沒有 benchmark 組員的 vt-gvisor 環境；在既有 Ubuntu WSL 安裝 Docker Engine，於 /var/lib/gvisor-ai-llm 安裝經 SHA-512 驗證的 runsc release-20261130.0，建立專用 Docker daemon。未修改其他子題或根目錄文件。
- Codex 撰寫固定 Python image、套件版本、合成資料生成器、獨立的 CSV 整數答案、矩陣驗證、量測 runner、權限 probes、接收器、Windows 操作腳本與圖表產生器。base image 已鎖定 digest；量測保存各次原始輸出、image ID、環境與 source SHA-256。
- 實際 preflight 確認 runc 與 KVM 可執行；systrap 在原 WSL 設定下失敗。debug log 顯示 seccomp notify rules 的 device or resource busy，而 Docker 回報 out of memory，與 benchmark 既有紀錄相符。
- 初次完整試跑的正常任務、權限對照與網路接收器檢查通過，但大量輸出測試使 runner 的容器清理等待逾時。Codex 修正自己撰寫的 runner：先停止 Docker client 並關閉 pipe，再移除容器；清理錯誤也保存 raw 診斷，接著重跑實際錯誤路徑確認。
- 實驗程式由 AI 撰寫，並非受測模型在每次正式量測即時生成。實驗不量 LLM 品質、prompt injection 成功率或真實 container escape。
- 組員已授權實作及 WSL 暫時調整；程式碼人工審閱、親自重跑與報告解讀仍待組員完成。AI 的執行檢查不等於組員已獨立驗證。
- 正式量測在同一次 WSL networkingMode=none 環境完成，runc、systrap、KVM 各 5 項任務、每項 20 次，共 300 筆，另有 15 筆不計入的試跑。全部通過正確性檢查，18 項權限、6 項生命週期、1 項接收器檢查亦通過。
- Codex 以另寫的核對工具從 342 份 raw 證據重建檢查，核對已知答案、runtime 順序、39 列統計與 16 個來源 hash，產生 verification.json；正式量測對應 commit 5b26be5，開始時工作樹乾淨。
- Codex 用 matplotlib 產生 PNG / SVG 並目視檢查兩張圖，整理結果、限制與各子題銜接方式。完整任務中位數為 runc 3.093 s、systrap 3.643 s、KVM 3.809 s；不以這台 WSL2 筆電推論所有 agent 或 GPU inference 的效能。
- 完成後確認暫時建立的 .wslconfig 已移除、Seccomp_filters 回到原先的 1，Ubuntu 對 gvisor.dev 的連線回傳 HTTP 200。紀錄在正式結果的 restoration.json。

## 分支整合

- 2026-12-06：組員要求建立新分支、push 並合併。Codex 建立 `ai-llm/experiments-round1`，保留組員對本檔兩個標題的調整，將 ai-llm 的實驗程式、結果與文件整合到最新 main；不改寫既有 commit。
- 本次整合以結果核對工具確認 raw 證據、答案、統計與來源 hash；未重跑容器實驗，亦不代表組員已獨立驗證實驗。

## 同一 session 的執行環境重用

- 2026-12-06，組員請 Codex 在做 PPT 前加深 ai-llm 實驗。Codex 選擇比較新容器和新 Python、重用容器和新 Python、重用容器和 Python 三種做法，沿用首輪 image 及固定 CSV 任務。
- Codex 實作固定請求協定、量測程式與報告驗證，讓 A 與 B 使用相同的子 Python 程序路徑，並以輪換方式平衡各條件的執行順序。每次回答都比對營收與資料筆數。
- 首次嘗試因專用 Docker daemon 的舊 PID 檔碰到已重用的 PID 而無法啟動。Codex 確認專用 daemon 沒有在使用該 PID 後，封存舊檔並重試。量測採用先前已授權的 WSL 暫時離線流程。
- 正式完成 36 個 session、360 次工具呼叫。Codex 核對每次答案、各組位置分布及來源 hash，並輸出報告、配對時間差與圖表。第二輪採用同一個 session 連續執行固定工具，分析以觀察到的工作流程總成本為限。
- 結束後確認沒有本輪測試容器殘留、暫建的 .wslconfig 已移除，Ubuntu 的 Seccomp_filters 回到 1，對外連線回傳 HTTP 200。
- 組員的獨立重跑與投影片內容審閱仍待進行。

## 工具呼叫空檔的記憶體與回覆延遲

- 2026-12-06，組員請 Codex 繼續完成值得補充的實驗。Codex 將第二輪的三種環境策略延伸到 5 秒空檔，量測空檔第 1、4 秒的 Ubuntu 端容器程序 PSS，以及第二次請求到答案的耗時。
- Codex 沿用第二輪的固定 CSV 工具、執行協定、image 與設定，也沿用 benchmark 的程序清單方法，確認每次取樣的 shim、後代與容器 init PID。關閉組則逐次確認容器和 shim 已移除。
- Codex 自動化執行 36 組比較，核對 72 次正確答案、72 筆記憶體快照、來源 hash 與輪換順序。以每輪配對比較計算記憶體與延遲差，製作結果圖及重跑說明。第三輪同時量到兩個指標，尚未測並行 session、長時間空檔或模型回應。組員尚待自行重跑。

## 多個 session 併發時的 PSS 與回覆延遲

- 2026-12-06，組員要求執行前一輪討論的併發實驗。Codex 用 systrap 量 1、4、8 個獨立 session 的第二波請求，控制空檔時間，使用共同的放行點計時並核對每個答案，另外從 WSL2 Ubuntu 讀取全部容器程序的 PSS。
- 首次量測有一批超過預先訂定的 PSS 取樣窗口而中止。Codex 將 Docker 身分查詢提到第一波前並合成一次批次查詢。第二次試跑因啟動期間的空白輸出中止，遂改用 Docker 的 JSON 回傳判定整批就緒。保留原本窗口及中止紀錄，再用新目錄重跑。
- 正式完成 36 批。Codex 核對 312 次請求答案、每批容器身分、輪換順序、量測程式的來源 SHA-256、PSS 原始值與加總，產生配對資料與投影片圖表。組員尚待獨立驗證。結束後確認暫時 WSL 設定已移除並恢復網路。

## 閒置期限的保留與回收策略

- 2026-12-06，組員請 Codex 繼續執行值得深入的實驗。Codex 選擇以 4 個 systrap session、2 秒與 8 秒空檔比較三種回收策略，將期限設定為介於兩者的 4 秒。沿用首輪 image 和前輪工具協定。
- Codex 撰寫量測和核對程式，保留各批釋放實際時間、PSS 快照、原始工具答案及次波完成時間。被回收的情況把新建容器的成本一併計入第二波回覆。
- 正式完成 36 個批次，Codex 核對 288 次答案、來源 hash、實際釋放時間、取樣窗口與程序 PSS 加總，並產生報告及圖表。組員尚待獨立驗證。

## 跨容器接續與本機模型

- 2026-12-06，組員希望補齊值得執行的實驗、整理 ai-llm 研究架構，並減少分支和提交。Codex 使用現有分支，沿用既有固定工具、image 與 WSL 測試流程。
- Codex 實作兩步 CSV 任務和三種控制組，分開驗證任務完成、前後容器 ID、恢復後的 JSON 雜湊，以及錯誤 session 識別的拒絕。第一步和第二步在相同 image 上以預先定義的工具執行。
- Codex 另外下載並核對 Qwen 公開權重與 llama.cpp CPU 套件的 SHA-256，在本機做模型工具路由 demo。先試跑兩種狀態的選擇，辨識出 llama.cpp stdout 尾端的結束標記並處理。模型時間與固定工具的效能實驗分開。
- 正式量測 18 批、36 個兩步 session。Codex 核對原始資料及 demo 實際模型輸出，確認在舊容器退出後於新容器還原業務 JSON、完成排名。結果、重跑說明與架構圖集中更新，模型權重和二進位檔未納入版本控制。組員尚待自行重跑及審閱。

## 12/8 口頭報告準備

- 2026-12-06，組員請 Codex 依其他子題的格式整理投影片設計與講稿。Codex 依原始報告選取 8 個 session 的併發對照、回收後的任務接續和實際 Qwen 工具紀錄，編排成 3 張投影片，並補上轉場與問答。實際試講與全組順序由組員確認。
- 組員提供 gVisor 官方部落格上的騰訊案例，指定把案例加進開場並製作三頁可編輯 PowerPoint。Codex 核對案例的每日沙箱執行量與相容性對照，調整講稿，製作可編輯流程、表格及備忘稿，並在 PowerPoint 重新開啟檢查三頁版面。
- 組員指出精簡版缺少完整實驗架構，要求呈現所有已完成實驗的圖表與結論。Codex 對照六輪原始報告及 README 的 A–G 模組，擴成 11 頁完整版，加入七張既有結果圖、權限表、架構總覽與 Qwen 紀錄。每頁附快速與完整講稿，保留三頁原檔供參照。結果圖以原始 PNG 嵌入，文字、流程與表格可編輯，報告時間待組員試講。
- 組員要求製作 100 秒內的繳交 demo。Codex 重跑本機 Qwen 與 gVisor systrap，以實跑輸出和 Docker 查詢結果錄製 57 秒中文字幕影片。核對工具選擇、前後容器 ID、舊容器移除、JSON 雜湊和排名答案，並確認影片可完整解碼及 WSL 原設定已恢復。全組合輯待整合。
- 組員指定交付實際終端機螢幕錄影。Codex 在專用 Ubuntu（WSL2）終端機重跑 Qwen 與 gVisor systrap，只擷取該視窗，使用約 34 秒的 MP4 替換前一版。已檢查首尾畫面、成片解碼、前後容器 ID、JSON 雜湊及排名結果，並還原 WSL 設定。
- 組員提供現場用投影片及 P1–P9 講稿，指定保留 P1。Codex 對照投影片順序和量測報告，調整其餘口語講稿，補上 Experiment overview 的轉場和 Qwen 期末影片導讀。投影片由組員定稿。
- 2026-12-16，組員請 Codex 同步 Git 分支。Codex 檢查本機的講稿修訂與新增投影片，確認 PowerPoint 封裝含十張投影片，並整理入庫。講稿與投影片內容沿用組員提供的版本。
- 2026-12-16，組員指定重錄約 1–2 分鐘的實跑終端機 demo，並自行配音。Codex 沿用既有 Qwen 工具路由與容器操作，實跑並查驗舊容器移除、前後容器 ID、JSON 的完整 SHA-256 和第 2 地區的正確營收。Codex 錄製 92 秒的 1080p 終端機畫面，完整解碼並抽看各段，對齊中文旁白稿的時間碼，最後恢復 WSL 設定。影片無音軌、無字幕，配音由組員負責。
- 組員指出老師在 12/24 看影片時，需要先知道這個任務和 AI／LLM 的關係。Codex 補上 12 秒片頭，呈現主機上的 Qwen 選工具、gVisor 容器內的 Python 執行，以及保留 session JSON 供下一個容器接續。Codex 將片頭接到實跑畫面，改寫六段旁白的第一段並重對時間碼，完整解碼及抽查新版影片的片頭、轉場與結尾。
- 組員更新中文講稿並錄製六段旁白，指定無編號的音檔為第一段。Codex 在本機依序對齊實跑畫面，修整各音檔首尾空白、統一響度，並調整畫面停留時間以配合原語速。配音成片約 108 秒，只有旁白音軌，講稿時間碼依成片更新。
