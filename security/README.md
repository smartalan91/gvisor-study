# gVisor 攻防

從攻擊者的角度比較一般容器（runc）和 gVisor（runsc）：容器裡的程式想取得 host 的資訊或資源時，哪些被 gVisor 擋下，哪些兩邊都擋，哪些兩邊都擋不住。12/8 報告的投影片內容與講稿見 [報告草稿](presentation/2026-12-08.md)。

gVisor 的架構（Sentry、systrap、Gofer、directfs）請見 [`roadmap/`](../roadmap/README.md#gvisor-如何隔離容器)，這裡不重複。

## 威脅模型

- **攻擊者**：已經能在容器內執行任意程式，例如不受信任的使用者程式或 AI agent 產生的程式。
- **目標**：取得 host 的資訊、讀寫 host 的檔案，或利用 host kernel 的介面。
- **比較方式**：同一台 VM、同一個 container image、同樣的指令和權限設定，只切換 `--runtime=runc` 與 `--runtime=runsc`。

## 實驗環境

| 項目 | 版本 |
|---|---|
| VM | VMware Workstation，Ubuntu 24.04.5 LTS，x86_64，未開巢狀虛擬化 |
| Host kernel | 7.0.0-38-generic |
| Docker | 29.1.3（Ubuntu `docker.io` 套件），containerd 2.2.1 |
| runc | 1.3.4 |
| runsc | release-20261123.2，預設 systrap platform |
| Container image | `ubuntu:24.04` |

和 [`benchmark/`](../benchmark/STATUS.md) 的環境不同（他們是 WSL2、kernel 6.6.87.2、runsc release-20261130.0）。這裡的結果是「成功或失敗」的行為比較，不是效能數字，不能和 benchmark 的數字放在一起比較。

## 結果總覽

| 攻擊目標 | 手法 | runc | gVisor | 結果 | 圖 |
|---|---|---|---|---|---|
| 偵察 host kernel 版本 | `uname -a`、`cat /proc/version` | 7.0.0-38-generic（和 host 相同） | 4.19.0-gvisor | **gVisor 守住** | [Fig. 8](figures/fig08_kernel_version.png) |
| 讀取 host kernel log | 加上 `--cap-add=SYSLOG` 後執行 `dmesg` | 讀到 host 的 kernel log | Sentry 產生的模擬訊息 | **gVisor 守住** | [Fig. 10](figures/fig10_dmesg_cap_syslog.png) |
| 讀取 host kernel log | 預設權限執行 `dmesg` | Operation not permitted | Operation not permitted | 平手 | [Fig. 9](figures/fig09_dmesg_default.png) |
| 讀取未共享的 host 檔案 | 直接存取 host 路徑 | No such file or directory | No such file or directory | 平手 | [Fig. 13](figures/fig13_host_file_isolation.png) |
| 修改唯讀檔案 | 寫入唯讀掛載的檔案 | Read-only file system | Permission denied | 平手 | [Fig. 14](figures/fig14_readonly_file.png) |
| 使用高風險 kernel 介面 | `io_uring_setup()` | EPERM | EPERM | 平手 | [Fig. 17](figures/fig17_io_uring.png) |
| 利用過度授權 | 寫入以 `:rw` 掛載的 host 資料夾 | Host 檔案被改 | Host 檔案被改 | **兩邊都破防** | [Fig. 16](figures/fig16_mount_rw.png) |

## 實驗

### 1. Kernel 版本偵察

攻擊 kernel 之前，攻擊者通常會先確認 kernel 版本，再找對應的已知漏洞。

```bash
for runtime in runc runsc; do
    sudo docker run --rm --runtime="$runtime" ubuntu:24.04 uname -a
    sudo docker run --rm --runtime="$runtime" ubuntu:24.04 cat /proc/version
done
```

runc 回傳的版本和編譯資訊與 host 完全相同。gVisor 回傳的是 Sentry 提供的 `4.19.0-gvisor`，不是 host 的 kernel，也不代表真的在執行 Linux 4.19。攻擊者從容器內拿不到 host 的 kernel 版本。

### 2. Kernel log（CAP_SYSLOG 對照）

```bash
for runtime in runc runsc; do
    sudo docker run --rm --runtime="$runtime" ubuntu:24.04 dmesg
    sudo docker run --rm --runtime="$runtime" --cap-add=SYSLOG ubuntu:24.04 dmesg
done
```

預設權限下兩邊都拒絕。給兩邊同樣的 `CAP_SYSLOG` 之後：

- runc 讀到 host 真正的 kernel log，裡面有 `docker0`、`veth` 等 host 網路介面的紀錄。
- gVisor 回傳 Sentry 自己產生的訊息，例如 `Starting gVisor...`、`Synthesizing system calls...`、`Ready!`。

這是唯一一個在相同權限下兩邊結果不同的實驗。runc 的隔離靠 host kernel 的權限檢查，權限一旦給出去，容器看到的就是 host kernel。gVisor 的容器面對的是 Sentry，給了權限也只能拿到 Sentry 的內容。這只驗證了 kernel log 的隔離，不代表 gVisor 能擋下特定漏洞。

### 3. Sentry system call 追蹤（原理佐證）

另外註冊一個開啟追蹤的 runtime：

```json
"runsc-trace": {
  "path": "/usr/bin/runsc",
  "runtimeArgs": ["--debug", "--debug-log=/var/log/runsc-trace/", "--strace"]
}
```

```bash
sudo docker run --rm --runtime=runsc-trace gvisor-test uname -r
sudo grep -hE 'uname\(|write\(' /var/log/runsc-trace/*.boot.txt
```

Sentry 的 log 裡有 `uname` 與 `write` 的 entry 和 exit 紀錄，`uname` 回傳 `4.19.0-gvisor`（[Fig. 12](figures/fig12_sentry_trace.png)）。這直接證明應用程式的 system call 由 Sentry 處理。這裡記錄的是應用程式的 system call，不是 Sentry 對 host 發出的 system call。

### 4. Host 檔案隔離與唯讀保護（CVE 背景的基準測試）

這兩個實驗原本規劃用來對照兩個歷史漏洞：

- **CVE-2024-21626（Leaky Vessels）**：runc 內部 file descriptor 管理不當，可能讓容器存取 host 檔案系統。runc 1.1.12 已修補。
- **CVE-2022-0847（Dirty Pipe）**：Linux kernel 的 pipe buffer 漏洞，可能改寫唯讀檔案的 page cache。5.10.102、5.15.25、5.16.11 已修補。

實驗環境的 runc（1.3.4）和 host kernel（7.0）都已修補，所以**兩個漏洞都沒有重現**。實際做的是正常情況下的基準測試：

- 讀取 host 上未共享的檔案：兩邊都找不到檔案。
- 以非 root 身分寫入唯讀掛載的檔案：兩邊都失敗，host 檔案內容不變，`/tmp` 的一般寫入兩邊都成功。

兩邊的錯誤訊息不同（runc 是 `Read-only file system`，gVisor 是 `Permission denied`），但測試同時設了非 root、檔案權限 444、唯讀掛載三層保護，無法從錯誤訊息判斷是哪一層先拒絕。

這兩個漏洞和 gVisor 的關係是：Leaky Vessels 發生在 runc 的實作裡，runsc 不走那段程式；Dirty Pipe 發生在 host kernel 的 pipe 實作裡，而 gVisor 的 pipe 由 Sentry 實作。這是架構上的推論，沒有實驗驗證。

### 5. 過度授權（gVisor 的極限）

```bash
echo ORIGINAL_HOST_DATA > data.txt
for runtime in runc runsc; do
    sudo docker run --rm --runtime="$runtime" -v "$PWD:/shared:ro" ubuntu:24.04 \
        sh -c 'cat /shared/data.txt; echo MODIFIED_DATA > /shared/data.txt'
    echo ORIGINAL_HOST_DATA > data.txt
    sudo docker run --rm --runtime="$runtime" -v "$PWD:/shared:rw" ubuntu:24.04 \
        sh -c 'echo MODIFIED_BY_CONTAINER > /shared/data.txt'
    cat data.txt
done
```

沒掛載時兩邊都讀不到，唯讀掛載時兩邊都只能讀。可讀寫掛載時，兩邊都把 host 檔案改成 `MODIFIED_BY_CONTAINER`（[Fig. 15](figures/fig15_mount_none_ro.png)、[Fig. 16](figures/fig16_mount_rw.png)）。gVisor 不會阻止使用者主動授權的存取，額外的隔離層不能取代最小權限原則。原本規劃的 `docker.sock` 掛載測試沒有做，以一般的 bind mount 代替。

### 6. io_uring

io_uring 是 Linux 的非同步 I/O 介面。小組 proposal 研究的 registered-file I/O 需要 `io_uring_register()`，這裡先測 `io_uring_setup()` 能不能用。測試程式直接呼叫 `syscall(SYS_io_uring_setup, 8, &params)`，以 `-static` 編譯後放進 image。

| 環境 | 結果 |
|---|---|
| Host | 成功，回傳 file descriptor 3 |
| runc | EPERM |
| runsc | EPERM |

Docker 的預設 seccomp 設定會擋 io_uring，gVisor 的 io_uring 預設停用（[Compatibility](https://gvisor.dev/docs/user_guide/compatibility/)）。兩邊回傳同樣的錯誤碼，所以這個實驗**無法判斷是哪一層擋下的**。開啟追蹤後，Sentry 的 log 裡找不到 `io_uring_setup` 的 entry 或 exit 紀錄（[Fig. 18](figures/fig18_io_uring_trace.png)），但這也不足以確定它沒有進入 Sentry。

## 限制

- 兩個歷史 CVE 都沒有重現，相關回合只能算基準測試加架構推論。
- 沒有量 gVisor 對 host 發出的 system call 數量，attack surface 的大小沒有數字。
- io_uring 的拒絕位置還沒確認，也還沒測 `io_uring_register()`。
- 每個實驗只在一個環境跑過，沒有在 benchmark 的環境重現。
- `cgroup` 的 CVE-2022-0492 原本列為選做，沒有執行。

## 截圖

[`figures/`](figures/) 的檔名對應實驗紀錄 Word 檔的 Fig. 編號。Fig. 1 到 7 是環境安裝的截圖，沒有放進 repo。
