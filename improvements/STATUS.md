# improvements 狀態

最後更新：2026-12-05

## 可以引用的結論

本子題整合 `benchmark/`（對比 `runc`、`gVisor systrap`、`gVisor KVM`、`Kata`）與 `security/` 的已驗證數據，歸納出 gVisor 的四大挑戰與對應改進建議（完整比較表與論述見 [`README.md`](README.md)）：

1. **網路尾端延遲與小區塊 I/O 效能落後**（來源：`benchmark/results/2026-12-03-round1/summary.md`、`benchmark/STATUS.md`）：
   - 雖然 `directfs` 已將 host 檔案開關壓至 5.8×（大勝 Kata 的 106×），但 `netstack` 是最大瓶頸：`nginx` 吞吐量剩 9%、**p99 延遲飆升至 32×（26.4 ms，遠差於 Kata 的 8.50 ms）**；`fio` 4 KiB 隨機讀取僅剩 32%（systrap）。
   - **建議**：優化 `netstack` 記憶體複製與尾端延遲，並強化小區塊 I/O 批次處理。
2. **systrap 攔截開銷、環境衝突與常駐記憶體成本**（來源：`benchmark/results/2026-12-03-round1/summary.md`、`benchmark/README.md`）：
   - 純記憶體 `tmpfs` 建寫刪仍慢 6.1×–11×；syscall patching 僅對 `mov $N,%eax; syscall` 有效，改用 `syscall()` 時延遲達 25×（1.91 µs）。
   - WSL2 預設網路模式下與 seccomp 衝突（`EBUSY`），Docker 誤報 `out of memory`。
   - 扣除 `containerd shim` 後，單容器常駐記憶體為 `45.2 MiB`（`runc` 的 47×），高密度部署仍有優化空間。
   - **建議**：放寬指令改寫規則、改善衝突診斷與降級提示，並針對高密度沙盒瘦身 Sentry 記憶體。
3. **Linux ABI 相容性與語意落差**（來源：`security/` 實驗報告）：
   - 模擬版本停留在 `4.19.0-gvisor`，`io_uring_setup()` 預設回傳 `EPERM`；唯讀檔案錯誤碼與 `runc` 不一致（`Permission denied` 對 `Read-only file system`）。
   - **建議**：以細粒度白名單受控開放現代高效能介面，並對齊錯誤碼語意與 tracing 紀錄。
4. **過度授權風險**（來源：`security/` 實驗報告）：
   - 掛載 `-v :rw` 時仍可修改 host 檔案。
   - **建議**：加入高風險掛載啟動警示與沙盒內 Runtime Monitoring 作為第二道防線。

*註：引用 `benchmark/` 數據時已同步註記其量測限制（WSL2 巢狀虛擬化環境，KVM 與 Kata 在裸機表現預期較佳）；未驗證的架構推測未列入本子題結論。*

## 進行中

- 12/8 口頭報告投影片與講稿審閱定稿（草稿在 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)，預計 2026-12-07 完成）。
- 12/24 前將依 `benchmark/` 後續補齊的完整設定對照與 host system call 統計，進一步細化各項改進建議的優先順序，並評估補做 `mincore()` 語意落差小實驗。

## 需要其他子題提供

- `benchmark/`：12/8 報告預計引用 `benchmark/results/2026-12-03-round1/figures/01_overview.png`（或 `slide_overview.png`）說明 gVisor 相對於 `runc` 與 `Kata` 的弱項。
- `ai-llm/`：若實測中有遇到 GPU（`nvproxy`）或高密度 AI Agent 沙盒的效能／記憶體痛點，歡迎提供，我們可於 12/24 前納入改進建議。

## 可以提供給其他子題

- 整合全組實測的比較總表、四大挑戰與改進建議（見 [`README.md`](README.md) 與 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)），可直接作為 12/8 全組報告的壓軸收尾。