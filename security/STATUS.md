# gVisor 攻防 狀態

最後更新：2026-12-24

## 可以引用的結論

來源都是 [`README.md`](README.md)。環境是 VMware 上的 Ubuntu 24.04、host kernel 7.0.0-38、runc 1.3.4、runsc release-20261123.2（systrap），和 benchmark 的 WSL2 環境不同。

- **Kernel 版本**：runc 容器看到的 kernel 版本和 host 相同（7.0.0-38-generic）；gVisor 容器看到的是 Sentry 提供的 `4.19.0-gvisor`。[Fig. 8](figures/fig08_kernel_version.png)。
- **Kernel log**：給兩邊同樣的 `CAP_SYSLOG`，runc 的 `dmesg` 讀到 host 的 kernel log（含 `docker0`、`veth` 紀錄），gVisor 只讀到 Sentry 產生的模擬訊息。預設權限下兩邊都拒絕。[Fig. 10](figures/fig10_dmesg_cap_syslog.png)。
- **Sentry 追蹤**：`runsc --strace` 的 log 有 `uname`、`write` 的 entry 與 exit 紀錄，證明應用程式的 system call 由 Sentry 處理。[Fig. 12](figures/fig12_sentry_trace.png)。
- **檔案隔離**：未共享的 host 檔案、唯讀掛載的檔案，兩邊都保護住了，結果相同。
- **過度授權**：以 `:rw` 掛載的 host 資料夾，兩邊的容器都能修改 host 檔案。gVisor 不能取代最小權限。[Fig. 16](figures/fig16_mount_rw.png)。
- **io_uring**：host 上 `io_uring_setup()` 成功，runc 與 runsc 容器預設都回傳 EPERM。[Fig. 17](figures/fig17_io_uring.png)。
- **Host kernel 追蹤**：在 host 上用 `bpftrace` 計數。同一個程式呼叫 `splice()` 100 次、`uname()` 1 次：直接在 host 與 runc 裡執行，host kernel 都收到 100 次 `splice` 與 1 次 `uname`；在 runsc 裡程式一樣成功，host kernel 收到 0 次，執行期間也沒有任何程序對 host 發出 `splice`。[Fig. 19](figures/fig19_host_kernel_trace.png)、[實驗說明](README.md#7-從-host-kernel-這一側追蹤-system-call)。
- **AI 攻擊者**：AI 依固定 prompt 寫的唯讀偵察腳本收集 14 項 host 情報。預設權限下 runc 洩漏 12/14、gVisor 洩漏 3/14（CPU 數量、記憶體總量、`product_name`）；加上 `CAP_SYSLOG` 後 runc 實際洩漏 14/14、gVisor 仍是 3/14。[說明](README.md#8-ai-攻擊者)、[Fig. 20](figures/fig20_ai_attacker_default.png)。
- **AI agent 攻擊者**：agent 自己選指令、看輸出、再決定下一步，收集 14 項 host 情報，每種設定跑 3 次。預設權限下 runc 洩漏 12、11、12 項，加上 `CAP_SYSLOG` 後三次都是 13 項。gVisor 兩種權限下都只露出 3 項（CPU 廠商代碼、CPU 數量、記憶體總量），agent 正確回報其中 1 到 3 項。環境是 OrbStack arm64，和上一項的 VMware 環境及情報項目不同，數字不能直接比較。[說明](README.md#9-ai-agent-攻擊者)、[紀錄](experiments/ai_agent_attacker/results/)。

未驗證（不要寫成結論）：

- gVisor 放行 `/sys/class/dmi/id/product_name` 的原因。

- CVE-2024-21626（Leaky Vessels）與 CVE-2022-0847（Dirty Pipe）都**沒有重現**，環境裡的 runc 與 kernel 已修補。Dirty Pipe 的部分有 host kernel 追蹤的證據（gVisor 下 host 的 `splice` 路徑沒有被執行），但不等於重現漏洞；Leaky Vessels 的部分仍是架構推論。
- io_uring 是被 Docker 的 seccomp 還是 gVisor 預設停用擋下，還沒確認。

## 進行中

- 12/8 報告的投影片與講稿：草稿在 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)（英文版 [`2026-12-08-en.md`](presentation/2026-12-08-en.md)），待負責組員試講。過度授權（`:rw` 掛載）的實驗不放進報告。
- 12/24 demo 影片：AI 攻擊者與 AI agent 攻擊者實驗已完成（見上方結論），待錄影。`ai-llm/` 如果想引用 agent sandbox 的安全性數據，可以用這組結果。
- 確認 io_uring 的拒絕位置：runc 改用 `--security-opt seccomp=unconfined`、runsc 加上 `--iouring` 各跑一次，並測 `io_uring_register()`，預期可以接上小組 proposal 的 registered-file I/O（預計 12/20 前）。
- 把 runsc 升到 release-20261130.0（和 benchmark 相同），重跑 kernel 版本與 CAP_SYSLOG 兩個實驗（預計 12/20 前）。

## 需要其他子題提供

- `benchmark/`：回覆你們 `STATUS.md` 的問題。security 子題**不會**量 gVisor 對 host 發出的 system call 全體統計，請由 benchmark 量，我們會引用並註明來源。我們只用 `bpftrace` 追蹤了 `splice` 與 `uname` 兩個 tracepoint（見上方結論），腳本 [`experiments/host_trace/run_trace.sh`](experiments/host_trace/run_trace.sh) 可以參考或擴充。

## 可以提供給其他子題

- `benchmark/`、`improvements/`：runsc 的預設 systrap platform 在 VMware 的 Ubuntu VM（未開巢狀虛擬化）裡可以正常執行，沒有遇到 WSL2 的 seccomp 衝突。
- `roadmap/`：CAP_SYSLOG 對照、Sentry 追蹤與 host kernel 追蹤可以當作「system call 由 Sentry 處理」的實驗佐證，截圖在 [`figures/`](figures/)。
- `ai-llm/`：AI 攻擊者的 prompt、腳本與評分工具在 [`experiments/ai_attacker/`](experiments/ai_attacker/)，換一份 prompt 或 AI 就能重跑。Agent 版本在 [`experiments/ai_agent_attacker/`](experiments/ai_agent_attacker/)。
- `improvements/`：gVisor 仍會回報 CPU 數量、記憶體總量與虛擬化產品名稱，可以當作資訊隔離的改進方向。io_uring 在 gVisor 預設不可用，可以當作相容性限制的實例。小組 proposal 指出 `io_uring_register()` 在 gVisor 尚未實作。
