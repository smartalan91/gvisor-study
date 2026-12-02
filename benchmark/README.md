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

`kata` 需要巢狀虛擬化，能否在實驗環境執行仍待驗證。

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
| Host | Windows 11，WSL2（kernel 6.6.87.2-microsoft-standard-WSL2） |
| Guest | Ubuntu 24.04（獨立的 WSL 發行版） |

WSL2 本身是一台 Hyper-V VM，所以 `runsc-kvm` 與 `kata` 是在巢狀虛擬化下執行，數字會比裸機差。gVisor 官方文件也指出，在 VM 內 systrap 通常比 KVM platform 快。

## 參考資料

- Young et al., *The True Cost of Containing: A gVisor Case Study*, HotCloud '19
- Anjali, Caraza-Harter, Swift, *Blending Containers and Virtual Machines: A Study of Firecracker and gVisor*, VEE '20
- Wang, Du, Liu, *Performance and isolation analysis of RunC, gVisor and Kata Containers runtimes*, Cluster Computing, 2022
- gVisor, [Platform Guide](https://gvisor.dev/docs/architecture_guide/platforms)、[Releasing Systrap](https://gvisor.dev/blog/2023/04/28/systrap-release/)、[Rootfs Overlay](https://gvisor.dev/blog/2023/05/08/rootfs-overlay/)
