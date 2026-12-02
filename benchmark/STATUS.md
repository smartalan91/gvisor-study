# benchmark 狀態

最後更新：2026-12-03

## 可以引用的結論

還沒有量測結果。

已確定的範圍（詳見 [`README.md`](README.md)）：
- 比較對象：runc、gVisor（systrap）、gVisor（KVM platform）、Kata Containers。Kata 能否在實驗環境執行未驗證。
- 量測項目：啟動時間、system call、記憶體配置、檔案 I/O、網路、純運算、記憶體用量。
- 實驗環境是 WSL2，用到 KVM 的組別是在巢狀虛擬化下執行。

## 進行中

- 建置實驗環境、驗證各 runtime 能否執行（預計 2026-12-04 完成）。
- 第一輪量測與初步圖表（預計 2026-12-07 完成，供 12/8 報告使用）。
- 完整實驗、設定對照、host system call 統計（預計 2026-12-20 完成）。

## 需要其他子題提供

- `security/`：攻防子題會不會量測 attack surface，例如 gVisor 對 host 發出的 system call 種類？會的話我們協調由誰做，避免重複。
- `ai-llm/`：有沒有希望我們量測的 AI agent sandbox 工作負載，例如 Python 冷啟動加 `pip install`？

## 可以提供給其他子題

- 各 runtime 的效能數字與圖表，完成後放在 `benchmark/results/`。
- 開銷來自哪個元件的分析，`improvements/` 可以拿來當改進方向的依據。
- 需要額外的量測可以提出，在 12/20 前都能加。
