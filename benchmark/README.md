# gVisor benchmarking / profiling

## 研究問題

gVisor 為了隔離付出多少效能代價？代價來自哪個元件？和 microVM 路線相比如何？

gVisor 官方的 [Performance Guide](https://gvisor.dev/docs/architecture_guide/performance/) 與常被引用的論文數字多半早於 2023 年。之後 gVisor 把預設 platform 換成 systrap，檔案系統也加入 rootfs overlay 與 directfs，所以我們在目前的版本上重新量測。

## 比較對象

| 代號 | Runtime | 隔離方式 |
|---|---|---|
| `runc` | runc | 一般容器，與 host 共用 kernel（基準） |
| `runsc-systrap` | gVisor，systrap platform | 使用者空間 kernel，以 seccomp 攔截 system call |
| `runsc-kvm` | gVisor，KVM platform | 使用者空間 kernel，以硬體虛擬化攔截 system call |
| `kata` | Kata Containers | 每個容器一台 microVM，有自己的 guest kernel |

### 版本與驗證狀態（2026-12-03）

| 代號 | 版本 | 在量測模式下的狀態 |
|---|---|---|
| `runc` | Docker Engine 29.10.1 內建 | 可執行 |
| `runsc-systrap` | runsc release-20261130.0 | 可執行（WSL 預設的網路模式下無法啟動，見「已知問題」） |
| `runsc-kvm` | runsc release-20261130.0 | 可執行 |
| `kata` | Kata Containers 4.4.0（QEMU、Rust runtime，guest kernel 6.18.62） | 可執行 |

四個 runtime 都註冊在同一個 Docker daemon，以 `docker run --runtime=<代號>` 切換（`runsc-systrap` 在 Docker 中的名稱是 `runsc`）。在量測模式下，四個 runtime 的容器都能透過 Docker bridge 互相連線。

## 量測項目

每個項目對應 gVisor 的一個元件，用來解釋開銷的來源。

| 面向 | 量測方式 | 對應的 gVisor 元件 |
|---|---|---|
| 啟動時間 | 重複建立並結束一個空容器 | sandbox 建立（Sentry、gofer） |
| System call | 重複呼叫 `getpid` 等輕量 system call | platform 的攔截成本 |
| 記憶體配置 | 重複 `mmap` / `munmap` | Sentry 的記憶體管理 |
| 檔案 I/O | 大量小檔的開啟與關閉、`fio` | gofer、directfs、rootfs overlay |
| 網路 | `iperf3`、nginx 壓力測試 | netstack |
| 純運算 | CPU-bound 的工作負載 | 預期接近原生，作為對照 |
| 記憶體用量 | 閒置容器在 host 上佔用的記憶體 | Sentry 本身的開銷 |

### Profiling

- **設定對照**：逐一切換 gVisor 的 platform、directfs、網路模式，估計各元件貢獻的開銷。
- **Host system call 統計**：比較 runc 容器與 gVisor Sentry 實際對 host kernel 發出的 system call 種類與次數。

## 實驗環境

| 項目 | 內容 |
|---|---|
| 硬體 | Intel Core i7-13620H（10 核 16 緒）、32 GB RAM |
| Host | Windows 11 家用版，WSL2（kernel 6.6.87.2-microsoft-standard-WSL2） |
| Guest | Ubuntu 24.04（獨立的 WSL 發行版 `vt-gvisor`，16 vCPU、約 15 GB RAM） |
| 量測模式 | WSL 的 `networkingMode=none` |

WSL2 本身是一台 Hyper-V VM，所以 `runsc-kvm` 與 `kata` 是在巢狀虛擬化下執行，數字會比裸機差。gVisor 官方文件也指出，在 VM 內 systrap 通常比 KVM platform 快。

### 量測模式

量測時把 WSL 的網路模式設成 `none`，量完再改回來。原因見「已知問題」：WSL 預設的網路模式會在每個行程上加一個 seccomp 過濾器，它讓 systrap 無法啟動，也會增加所有 runtime 的 system call 成本。

```powershell
.\tools\wsl-net.ps1 none       # 量測前：關閉 WSL 網路並重啟 WSL
.\tools\wsl-net.ps1 mirrored   # 量測後：恢復
```

這個指令會修改 `%USERPROFILE%\.wslconfig` 並執行 `wsl --shutdown`，所有 WSL 發行版都會被停止。量測模式下 WSL 沒有對外網路，所以容器映像檔要先下載或建好；容器之間的網路不受影響。

我們也嘗試過改用 VMware Workstation 的 VM，但它需要先關閉 Windows hypervisor 才能使用巢狀虛擬化，而這台 Windows 11 家用版的 hypervisor 關不掉，所以放棄。

### 建置

在 Ubuntu 24.04 上以 root 依序執行：

```bash
bash setup/01_docker_gvisor.sh   # Docker Engine、gVisor，註冊 runsc 與 runsc-kvm
bash setup/03_kata.sh            # Kata Containers，註冊 kata
bash setup/02_smoke_test.sh runc runsc runsc-kvm kata
```

`02_smoke_test.sh` 在每個 runtime 下各跑一個容器，印出容器看到的 kernel 版本並測試對外網路。gVisor 的容器會看到 `4.19.0-gvisor`，Kata 的容器會看到 guest kernel 的版本。

## 已知問題：systrap 與 WSL2 的 seccomp 過濾器衝突

`runsc`（systrap）在 WSL2 預設的網路模式下無法啟動，Docker 回報的錯誤是 `creating process: out of memory`。這個訊息會誤導，實際原因在 runsc 的 debug log：

```
Failed to create new memory manager: failed to create a syscall thread:
failed to install seccomp notify rules: device or resource busy
```

我們驗證到的事實：

- WSL 發行版的 PID 1 帶有一個 seccomp 過濾器（`/proc/1/status` 的 `Seccomp_filters: 1`），所有行程都繼承它，連 `--security-opt seccomp=unconfined` 的容器也有。
- 這個過濾器在 `networkingMode=mirrored` 與 WSL 自動退回的 VirtioProxy 模式下都存在。
- systrap 啟動時要安裝自己的 seccomp user notification listener，kernel 回傳 `EBUSY`。
- `runsc-kvm` 不使用這個機制，所以不受影響。
- 把網路模式設成 `none` 後，PID 1 沒有過濾器（`Seccomp: 0`、`Seccomp_filters: 0`），systrap 正常啟動。所以這個過濾器是跟著 WSL 的網路功能來的。

來自其他專案的回報，我們尚未自行驗證：

- Linux 規定一條 seccomp 過濾器鏈上只能有一個 listener，WSL 為了攔截 `bind()` 已經佔用了它。
- 改用 `networkingMode=nat` 也可以避開。這台機器設定 NAT 會失敗並退回 VirtioProxy，所以無法測試。

這個過濾器也會讓每個 host system call 多經過一次過濾，所以即使是能執行的 runtime，在預設模式下量到的 system call 成本也會偏高。因此四個 runtime 一律在 `networkingMode=none` 下量測。

## 參考資料

- Young et al., *The True Cost of Containing: A gVisor Case Study*, HotCloud '19
- Anjali, Caraza-Harter, Swift, *Blending Containers and Virtual Machines: A Study of Firecracker and gVisor*, VEE '20
- Wang, Du, Liu, *Performance and isolation analysis of RunC, gVisor and Kata Containers runtimes*, Cluster Computing, 2022
- gVisor, [Platform Guide](https://gvisor.dev/docs/architecture_guide/platforms)、[Releasing Systrap](https://gvisor.dev/blog/2023/04/28/systrap-release/)、[Rootfs Overlay](https://gvisor.dev/blog/2023/05/08/rootfs-overlay/)
