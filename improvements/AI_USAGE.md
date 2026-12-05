# AI 使用紀錄

## 2026-12-05

- 組員確定負責 `improvements` 子題，在檢視 `security` 攻防報告、確認 `io_uring` 已被實測後，決定不重複做相同實驗，改以整合組內實測數據並提出改進建議為主。
- 依據 repo 內的 `AGENTS.md`、`benchmark` 與 `roadmap` 的報告草稿及 `security` 實驗報告，對齊全組格式與專有名詞，先產出 `STATUS.md`、`README.md` 與 12/8 報告初稿。
- 組員審閱初稿後，指出初稿偏重整理官方既有的未來規劃，容易與 `roadmap` 子題重疊，因此決定調整方向：以組內 `benchmark`（`runc`、`gVisor systrap`、`gVisor KVM`、`Kata`）與 `security` 的實測痛點為依據，改寫為我們自己歸納出的四大挑戰與改進建議。
- 組員補充提供 `benchmark` 的 `summary.md` 完整數據，並說明各指標的比較方式、百分比換算與 `p99` 尾端延遲的意義，確認理解無誤後，將 `nginx` p99 延遲、純記憶體 `tmpfs` 開銷與不含 shim 的常駐記憶體等關鍵數據整合進 `README.md`、`STATUS.md` 與 12/8 簡報講稿。
- 12/8 投影片內容的最終審閱與試講時間仍待組員確認。