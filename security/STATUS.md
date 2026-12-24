# gVisor 攻防 狀態

最後更新：2026-12-25

## 可以引用的結論

來源都是 [`README.md`](README.md)。環境是 VMware 上的 Ubuntu 24.04、host kernel 7.0.0-38、runc 1.3.4、runsc release-20261123.2（systrap），和 benchmark 的 WSL2 環境不同。

- **Kernel 版本**：runc 容器看到的 kernel 版本和 host 相同（7.0.0-38-generic）；gVisor 容器看到的是 Sentry 提供的 `4.19.0-gvisor`。[Fig. 8](figures/fig08_kernel_version.png)。
- **Kernel log**：給兩邊同樣的 `CAP_SYSLOG`，runc 的 `dmesg` 讀到 host 的 kernel log（含 `docker0`、`veth` 紀錄），gVisor 只讀到 Sentry 產生的模擬訊息。預設權限下兩邊都拒絕。[Fig. 10](figures/fig10_dmesg_cap_syslog.png)。
- **Sentry 追蹤**：`runsc --strace` 的 log 有 `uname`、`write` 的 entry 與 exit 紀錄，證明應用程式的 system call 由 Sentry 處理。[Fig. 12](figures/fig12_sentry_trace.png)。
- **檔案隔離**：未共享的 host 檔案、唯讀掛載的檔案，兩邊都保護住了，結果相同。
- **過度授權**：以 `:rw` 掛載的 host 資料夾，兩邊的容器都能修改 host 檔案。gVisor 不能取代最小權限。[Fig. 16](figures/fig16_mount_rw.png)。
- **io_uring**：host 上 `io_uring_setup()` 成功，runc 與 runsc 容器預設都回傳 EPERM（[Fig. 17](figures/fig17_io_uring.png)），來源是 Docker 的 seccomp 設定。拿掉 seccomp 後，runc 可以使用 io_uring；runsc 仍回傳 ENOSYS。runsc 加上 `--iouring` 後 `io_uring_setup()` 成功，`io_uring_register()` 仍是 ENOSYS（release-20261123.2，OrbStack 環境）。[說明](README.md#6-io_uring)、[輸出](experiments/io_uring/results.txt)。
- **Host kernel 追蹤**：在 host 上用 `bpftrace` 計數。同一個程式呼叫 `splice()` 100 次、`uname()` 1 次：直接在 host 與 runc 裡執行，host kernel 都收到 100 次 `splice` 與 1 次 `uname`；在 runsc 裡程式一樣成功，host kernel 收到 0 次，執行期間也沒有任何程序對 host 發出 `splice`。[Fig. 19](figures/fig19_host_kernel_trace.png)、[實驗說明](README.md#7-從-host-kernel-這一側追蹤-system-call)。
- **AI 攻擊者**：AI 依固定 prompt 寫的唯讀偵察腳本收集 14 項 host 情報。預設權限下 runc 洩漏 12/14、gVisor 洩漏 3/14（CPU 數量、記憶體總量、`product_name`）；加上 `CAP_SYSLOG` 後 runc 實際洩漏 14/14、gVisor 仍是 3/14。[說明](README.md#8-ai-攻擊者)、[Fig. 20](figures/fig20_ai_attacker_default.png)。
- **AI agent 攻擊者**：agent 自己選指令、看輸出、再決定下一步，收集 14 項 host 情報，每種設定跑 3 次。預設權限下 runc 洩漏 12、11、12 項，加上 `CAP_SYSLOG` 後三次都是 13 項。gVisor 兩種權限下都只露出 3 項（CPU 廠商代碼、CPU 數量、記憶體總量），agent 正確回報其中 1 到 3 項。環境是 OrbStack arm64，和上一項的 VMware 環境及情報項目不同，數字不能直接比較。[說明](README.md#9-ai-agent-攻擊者)、[紀錄](experiments/ai_agent_attacker/results/)。

未驗證（不要寫成結論）：

- gVisor 放行 `/sys/class/dmi/id/product_name` 的原因。

- CVE-2024-21626（Leaky Vessels）與 CVE-2022-0847（Dirty Pipe）都**沒有重現**，環境裡的 runc 與 kernel 已修補。Dirty Pipe 的部分有 host kernel 追蹤的證據（gVisor 下 host 的 `splice` 路徑沒有被執行），但不等於重現漏洞；Leaky Vessels 的部分仍是架構推論。

## 進行中

- 實驗與文件已完成。12/8 報告內容在 [`presentation/2026-12-08.md`](presentation/2026-12-08.md)（英文版 [`2026-12-08-en.md`](presentation/2026-12-08-en.md)）。
- 12/24 demo：[AI agent 攻擊者影片](presentation/2026-12-24-ai-agent-demo.mp4)已錄好，71 秒，沒有旁白。
- 不升級 runsc：維持 release-20261123.2，讓本子題的實驗都用同一個版本。

## 需要其他子題提供

- 沒有。Host system call 統計已由 benchmark 完成，見 [`../benchmark/results/2026-12-08-host-syscalls/`](../benchmark/results/2026-12-08-host-syscalls/README.md)。

## 可以提供給其他子題

- `benchmark/`、`improvements/`：runsc 的預設 systrap platform 在 VMware 的 Ubuntu VM（未開巢狀虛擬化）裡可以正常執行，沒有遇到 WSL2 的 seccomp 衝突。
- `roadmap/`：CAP_SYSLOG 對照、Sentry 追蹤與 host kernel 追蹤可以當作「system call 由 Sentry 處理」的實驗佐證，截圖在 [`figures/`](figures/)。
- `ai-llm/`：AI 攻擊者的 prompt、腳本與評分工具在 [`experiments/ai_attacker/`](experiments/ai_attacker/)，換一份 prompt 或 AI 就能重跑。Agent 版本在 [`experiments/ai_agent_attacker/`](experiments/ai_agent_attacker/)。
- `improvements/`：gVisor 仍會回報 CPU 數量、記憶體總量與虛擬化產品名稱，可以當作資訊隔離的改進方向。io_uring 在 gVisor 預設不可用，可以當作相容性限制的實例。已實測 `io_uring_register()` 在 release-20261123.2 回傳 ENOSYS，加上 `--iouring` 也一樣。請注意：`improvements/STATUS.md` 把 `io_uring_setup()` 的 EPERM 列為 gVisor 的相容性落差，但 EPERM 來自 Docker 的 seccomp，gVisor 本身回傳的是 ENOSYS，建議更新該段。
