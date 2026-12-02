# benchmark 狀態

最後更新：2026-12-03

## 可以引用的結論

還沒有效能量測結果。

已驗證（詳見 [`README.md`](README.md)）：
- 實驗環境是 WSL2（kernel 6.6.87.2）內的 Ubuntu 24.04。runc、gVisor systrap、gVisor KVM platform（runsc release-20261130.0）、Kata Containers 4.4.0（QEMU）都能透過 Docker 29.10.1 執行，容器之間也能透過 Docker bridge 連線。用到 KVM 的組別是在巢狀虛擬化下執行。
- gVisor 預設的 systrap platform 在 WSL2 的 mirrored 網路模式下無法啟動。原因是 WSL 在每個行程上裝了 seccomp 過濾器，systrap 要安裝自己的 seccomp user notification listener 時 kernel 回傳 `EBUSY`。Docker 顯示的錯誤訊息是誤導的 `out of memory`。
- 把 WSL 的網路模式設成 `none` 後過濾器消失，systrap 正常啟動。所有量測都在這個模式下進行。

未驗證：
- 上述過濾器是 WSL 為了攔截 `bind()` 而裝的。這是其他專案的回報。

已確定的範圍：
- 比較對象：runc、gVisor（systrap）、gVisor（KVM platform）、Kata Containers。
- 量測項目：啟動時間、system call、記憶體配置、檔案 I/O、網路、純運算、記憶體用量。

## 進行中

- 量測腳本、第一輪量測與初步圖表（預計 2026-12-07 完成，供 12/8 報告使用）。
- 完整實驗、設定對照、host system call 統計（預計 2026-12-20 完成）。

## 需要其他子題提供

- `security/`：攻防子題會不會量測 attack surface，例如 gVisor 對 host 發出的 system call 種類？會的話我們協調由誰做，避免重複。
- `ai-llm/`：有沒有希望我們量測的 AI agent sandbox 工作負載，例如 Python 冷啟動加 `pip install`？

## 可以提供給其他子題

- 各 runtime 的安裝腳本在 `benchmark/setup/`，需要實驗環境的子題可以直接用。在 WSL2 上使用 gVisor 要先看 `README.md` 的「已知問題」。
- `roadmap/`、`improvements/`：systrap 與 WSL2 衝突的案例可以當作 gVisor 相容性限制的實例。
- 各 runtime 的效能數字與圖表，完成後放在 `benchmark/results/`。
- 開銷來自哪個元件的分析，`improvements/` 可以拿來當改進方向的依據。
- 需要額外的量測可以提出，在 12/20 前都能加。
