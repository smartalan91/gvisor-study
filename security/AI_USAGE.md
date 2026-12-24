# AI 工具使用說明（security 子題）

工具：Claude（claude.ai，模型 Claude Opus 5.5）、Claude Code（模型 Claude Opus 5.6，2026-12-24 起）與 ChatGPT。

分工原則：題目方向、要不要做某個實驗、結果怎麼解讀由負責組員決定；實驗規劃、指令、文件初稿由 AI 產生，組員在 VM 裡親自執行所有實驗並截圖。例外是 2026-12-24 的 AI agent 攻擊者實驗與 2026-12-25 的 io_uring 對照實驗，由 Claude Code 執行。

以下依對話紀錄整理，標「待確認」的部分請負責組員補充或修正。

## 重點紀錄

| 日期 | AI 做的事 | 組員的決定與驗證 |
|---|---|---|
| 2026-12-02 | Claude 讀小組 proposal 與分工，提出「同一個攻擊分別在 runc 與 runsc 上執行」的展示方式，規劃 Round 0 到 4 與時程，寫成 `gvisor_attack_defense_plan.md`。 | 決定負責範圍與展示方向。 |
| 2026-12-02 | ChatGPT 協助架設環境、提供各回合的指令，並把結果整理成實驗紀錄與 Word 報告。（待確認細節） | 在 VMware 的 Ubuntu VM 上親自執行所有實驗、截圖。決定使用已更新的 runc 與 kernel，不另外架設有漏洞的舊版本環境（待確認原因）。 |
| 2026-12-02 | 整理實驗紀錄時，把 Leaky Vessels 與 Dirty Pipe 兩個回合明確標為「基準測試，沒有重現漏洞」，結論不宣稱 gVisor 擋下了這兩個 CVE。 | 同意這個寫法。 |
| 2026-12-02 | Claude 審閱實驗紀錄與 Word 報告，指出多數實驗兩邊結果相同、攻防感不足，建議補 io_uring 拒絕位置的對照實驗、host system call 統計，並把 CVE 回合改成「漏洞路徑分析」；也列出 Word 缺圖、截圖需重截等問題。 | 考量全組報告只有 10 分鐘，決定只把兩個結果不同的實驗放進報告，其他實驗做成總表。 |
| 2026-12-03 | Claude 依組員的決定，把總表改寫成「攻擊目標、手法、勝負」的框架，讓報告呈現攻防的結構。 | 提出疑問：這樣算不算攻防大戰。 |
| 2026-12-05 | Claude 讀組內 repo 的 `AGENTS.md` 與其他子題的 `STATUS.md`，依相同格式寫出本資料夾的 `README.md`、`STATUS.md`、報告草稿，並從 Word 報告取出截圖、對照 Fig. 編號放進 `figures/`。發現 benchmark 子題詢問 attack surface 量測，在 `STATUS.md` 回覆由 benchmark 負責。 | 詢問實驗環境是否要和 benchmark 統一；AI 建議不必重做、註明差異即可（待組員決定）。待審閱文件內容與報告講稿。 |
| 2026-12-06 | Claude 從頭講解 gVisor 的原理與每個實驗的意義，出小測驗確認理解。依組員的回饋，把報告改成以 AI agent 為動機的開場，加上「攻擊者闖四關」的結構，並提出 12/24 demo 讓 AI 扮演攻擊者。 | 對照評分標準，認為原本的報告動機與創意不足，要求改版。 |
| 2026-12-06 | 組員認為實驗太淺，Claude 提出從 host kernel 這一側追蹤 system call 的實驗，撰寫 `splice-test.c` 與 `run_trace.sh`。Claude 嘗試透過電腦操作在 VM 中執行，但誤開了另一個 VMware 視窗而中止。之後解讀結果，更新 README、STATUS、講稿與表格圖。 | 決定拿掉過度授權的實驗、採用 host kernel 追蹤實驗；在 VM 中親自執行腳本並截圖（Fig. 19）。 |
| 2026-12-06 | Claude 設計 AI 攻擊者實驗：撰寫 prompt（`PROMPT.md`），扮演攻擊者依 prompt 產生 `recon.sh`，並撰寫在三個環境執行與評分的工具；以假資料測試評分流程。解讀結果時，指出評分程式把 runc 的日誌行數誤判為未洩漏。 | 要求把開場預告的 AI 攻擊者實驗做完；在 VM 中親自執行兩輪（預設權限、CAP_SYSLOG）並截圖（Fig. 20、21）。 |
| 2026-12-24 | Claude Code 指出原本的 AI 攻擊者只是 AI 寫的固定腳本。之後建立 OrbStack 測試環境，撰寫 agent 迴圈與評分程式（`experiments/ai_agent_attacker/`），執行 12 次正式實驗並更新文件。試跑後修正兩個評分問題：硬碟清單的標準答案不完整；gVisor 顯示了真的記憶體總量但 agent 不相信，原本被算成隱藏。錄 demo 時又發現 CPU 數量有同樣的漏算，修正後以原始紀錄重新評分，沒有重跑正式實驗；agent 回報的項數不變。Claude 也錄製了 demo 畫面。Claude 同時也是實驗中的攻擊者。 | 要求改成真的由 agent 攻擊，並比較 runc 與 runsc 洩漏的資訊；要求 gVisor 版本維持不變；同意放進本資料夾並 push；看過第一版 demo 後，決定修正評分並重錄。組員尚未獨立重跑。 |
| 2026-12-25 | Claude Code 檢查整個 repo 的連結、個人資料與過期內容，整理本資料夾的 `README.md` 與 `STATUS.md`。撰寫並執行 io_uring 對照實驗（`experiments/io_uring/`），確認 EPERM 來自 Docker 的 seccomp，gVisor 本身另外回傳 ENOSYS。 | 要求 repo 完整、可以展示。這個實驗組員尚未獨立重跑。 |
