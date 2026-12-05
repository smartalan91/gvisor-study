# gVisor 攻防 狀態

最後更新：2026-12-06

## 可以引用的結論

來源都是 [`README.md`](README.md)。環境是 VMware 上的 Ubuntu 24.04、host kernel 7.0.0-38、runc 1.3.4、runsc release-20261123.2（systrap），和 benchmark 的 WSL2 環境不同。

- **Kernel 版本**：runc 容器看到的 kernel 版本和 host 相同（7.0.0-38-generic）；gVisor 容器看到的是 Sentry 提供的 `4.19.0-gvisor`。[Fig. 8](figures/fig08_kernel_version.png)。
- **Kernel log**：給兩邊同樣的 `CAP_SYSLOG`，runc 的 `dmesg` 讀到 host 的 kernel log（含 `docker0`、`veth` 紀錄），gVisor 只讀到 Sentry 產生的模擬訊息。預設權限下兩邊都拒絕。[Fig. 10](figures/fig10_dmesg_cap_syslog.png)。
- **Sentry 追蹤**：`runsc --strace` 的 log 有 `uname`、`write` 的 entry 與 exit 紀錄，證明應用程式的 system call 由 Sentry 處理。[Fig. 12](figures/fig12_sentry_trace.png)。
- **檔案隔離**：未共享的 host 檔案、唯讀掛載的檔案，兩邊都保護住了，結果相同。
- **過度授權**：以 `:rw` 掛載的 host 資料夾，兩邊的容器都能修改 host 檔案。gVisor 不能取代最小權限。[Fig. 16](figures/fig16_mount_rw.png)。
- **io_uring**：host 上 `io_uring_setup()` 成功，runc 與 runsc 容器預設都回傳 EPERM。[Fig. 17](figures/fig17_io_uring.png)。

未驗證（不要寫成結論）：

- CVE-2024-21626（Leaky Vessels）與 CVE-2022-0847（Dirty Pipe）都**沒有重現**，環境裡的 runc 與 kernel 已修補。「gVisor 不受這兩個漏洞影響」是架構上的推論。
- io_uring 是被 Docker 的 seccomp 還是 gVisor 預設停用擋下，還沒確認。

## 進行中

- 12/8 報告的投影片與講稿：草稿在 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)，待負責組員審閱、試講。
- 12/24 demo 規劃：讓 AI 扮演容器裡的攻擊者，寫一段只做資訊收集的程式（查版本、讀日誌、看網路設備），分別在 runc 與 runsc 執行並比較結果。`ai-llm/` 如果有合適的 agent 工作負載，可以一起用。
- 確認 io_uring 的拒絕位置：runc 改用 `--security-opt seccomp=unconfined`、runsc 加上 `--iouring` 各跑一次，並測 `io_uring_register()`，預期可以接上小組 proposal 的 registered-file I/O（預計 12/20 前）。
- 把 runsc 升到 release-20261130.0（和 benchmark 相同），重跑 kernel 版本與 CAP_SYSLOG 兩個實驗（預計 12/20 前）。

## 需要其他子題提供

- `benchmark/`：回覆你們 `STATUS.md` 的問題。security 子題**不會**另外量 gVisor 對 host 發出的 system call，請由 benchmark 量，我們會引用並註明來源。這組數字可以當作 attack surface 的量化證據。

## 可以提供給其他子題

- `benchmark/`、`improvements/`：runsc 的預設 systrap platform 在 VMware 的 Ubuntu VM（未開巢狀虛擬化）裡可以正常執行，沒有遇到 WSL2 的 seccomp 衝突。
- `roadmap/`：CAP_SYSLOG 對照與 Sentry 追蹤可以當作「system call 由 Sentry 處理」的實驗佐證，截圖在 [`figures/`](figures/)。
- `improvements/`：io_uring 在 gVisor 預設不可用，可以當作相容性限制的實例。小組 proposal 指出 `io_uring_register()` 在 gVisor 尚未實作。
