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

| 面向 | 量測方式 | 重複次數 | 對應的 gVisor 元件 |
|---|---|---|---|
| 啟動時間 | `docker run --rm alpine true` 從下指令到結束的時間 | 20 | sandbox 建立（Sentry、Gofer） |
| System call | 連續呼叫 `getppid` 2 秒，算每次的時間。分別用 libc 的 `getppid()` 與 `syscall(SYS_getppid)` 呼叫 | 5 | platform 的攔截成本 |
| 記憶體配置 | `mmap` + `munmap` 64 KiB；`mmap` 1 MiB 後每個 page 寫一個 byte | 5 | Sentry 的記憶體管理、page fault 的處理 |
| 檔案 metadata | open + close 既有的檔案；建立、寫入 4 KiB、刪除。各在 image rootfs、bind mount、tmpfs 上做一次 | 5 | Gofer、directfs、rootfs overlay、Sentry 內部的 tmpfs |
| 檔案讀寫 | `fio` 在 bind mount 上循序（1 MiB）與隨機（4 KiB）讀寫 256 MiB 的檔案，各 8 秒 | 5 | 同上 |
| 網路吞吐量 | `iperf3` 10 秒，傳入與傳出兩個方向 | 3 | netstack |
| HTTP | nginx 提供 1 KiB 的靜態檔，`wrk` 用 64 條連線壓 10 秒；另測每個 request 開新連線 | 3 | netstack、檔案讀取 |
| 純運算 | 512×512 矩陣乘法 60 次 | 5 | 幾乎不做 system call，預期接近 runc，作為對照 |
| 記憶體用量 | 閒置容器的 containerd shim 及其所有子行程的 PSS 總和 | 3 | Sentry、Gofer 本身的開銷（Kata 則是 QEMU） |

### 量測方法

- 四個 runtime 執行同一個映像檔 `vt-bench`（[`image/`](image/)）。micro-benchmark 是我們自己寫的 C 程式（[`image/src/`](image/src/)），靜態連結，不依賴映像檔裡的其他東西。
- 除了啟動時間與記憶體用量，每個容器都限制 `--cpus 2 --memory 2g`，避免某個 runtime 因為用了更多核心而佔便宜。
- 網路測試的 server 在受測的 runtime 裡，client 固定是不設資源限制的 runc 容器，兩者透過 Docker bridge 連線。
- `fio` 用 buffered I/O，而且不清 host 的 page cache。要比的是各 runtime 的 I/O 路徑，不是磁碟；如果讓 `fio` 清 cache，只有 runc 會真的讀磁碟，gVisor 與 Kata 反而看起來比原生快。
- 每一輪輪流更換 runtime 的先後順序，正式量測前每個 runtime 先跑一個不計入的容器。
- 結果取各次量測的中位數，圖上另外畫出最小值到最大值。

驅動程式是 [`run/bench.py`](run/bench.py)，只用 Python 標準函式庫。每量完一筆就寫進 `records.jsonl`，容器的原始輸出留在 `raw/`。

### 執行量測

```powershell
# 第一次，或 image/ 有修改時（docker build 要連 registry，量測模式下會失敗）
wsl -d vt-gvisor -u root -- bash /mnt/c/<repo 路徑>/benchmark/run/build_image.sh

# 跑一輪：切到量測模式、量測、把結果複製到 results\<名稱>、切回一般模式、畫圖
.\benchmark\tools\measure.ps1 -Name <名稱>          # 完整一輪，約 35 分鐘
.\benchmark\tools\measure.ps1 -Name try -Quick      # 約 4 分鐘，只用來確認流程能跑
```

只想重畫圖：`python benchmark\run\plot.py benchmark\results\<名稱>`（需要 matplotlib）。

### Profiling

- **設定對照**：把 gVisor 的 syscall patching、directfs、rootfs overlay、netstack 一次關掉一個，各跑完整一輪，看每個功能省下多少成本。額外的 runtime 由 [`setup/04_ablation_runtimes.sh`](setup/04_ablation_runtimes.sh) 註冊。
- **Host system call 統計**：用 bpftrace 在 host kernel 上計數，比較各 runtime 的容器做同一件事時，host 實際收到哪些 system call、各幾次。

```powershell
# 設定對照：約 45 分鐘，再整理成表和圖
.\benchmark\tools\measure.ps1 -Name <名稱> -Runtimes runc,runsc,runsc-nopatch,runsc-nodirectfs,runsc-nooverlay,runsc-hostnet -NoPlot
python benchmark\run\ablation.py benchmark\results\<名稱>

# Host system call 統計：約 5 分鐘。第一次要先在有網路時安裝 bpftrace
wsl -d vt-gvisor -u root -- bash /mnt/c/<repo 路徑>/benchmark/setup/05_tracing.sh
.\benchmark\tools\trace.ps1 -Name <名稱> -Runtimes runc,runsc,runsc-kvm,kata,runsc-nopatch,runsc-nodirectfs
```

結果見下方的「Profiling 結果」。

### 現場示範

[`demo/demo.py`](demo/demo.py) 在各 runtime 下執行同一組測試程式，每跑完一個就印出一列，給 demo 影片用。每個測試只跑 1 秒，數字只用來示範，不用來引用。

```powershell
.\benchmark\tools\wsl-net.ps1 none        # 先切到量測模式
.\benchmark\tools\demo.ps1 compare        # 四個 runtime：純運算、一次 system call、開 host 的檔案
.\benchmark\tools\demo.ps1 switches       # gVisor 預設、關 syscall patching、關 directfs
.\benchmark\tools\wsl-net.ps1 mirrored    # 結束後切回來
```

加上 `-Record` 會把輸出和每一段出現的時間存成 `demo/recordings/<場景>.cast`（asciicast 格式），[`demo/render.py`](demo/render.py) 再把它畫成 1080p 的影片。這樣做出來的影片是把實際的輸出照實際的時間重播，不是螢幕錄影。`render.py` 需要 Pillow 與 ffmpeg。

```powershell
.\benchmark\tools\demo.ps1 compare -Record
python benchmark\demo\render.py benchmark\demo\recordings\compare.cast benchmark\demo\recordings\compare.mp4
```

## 第一輪結果（2026-12-03）

四個 runtime 共 500 筆量測，沒有失敗的。完整數字在 [`results/2026-12-03-round1/summary.md`](results/2026-12-03-round1/summary.md)，分項的圖在同一個資料夾的 `figures/`。

![各 runtime 相對於 runc 的成本倍數](results/2026-12-03-round1/figures/01_overview.png)

### 量到的事實

1. **純運算沒有代價。** 矩陣乘法在四個 runtime 下都是 1.78 到 1.79 秒。
2. **gVisor 的代價在 system call。** 一次 `getppid()`：runc 74.6 ns，gVisor systrap 746 ns（10 倍），gVisor KVM 392 ns（5.3 倍）。
3. **systrap 的 system call 成本取決於指令怎麼寫。** 同一個 system call 改用 `syscall(SYS_getppid)` 呼叫，systrap 變成 1.91 µs（25 倍），其他三個 runtime 不變。原因是 systrap 會把 `mov $N,%eax; syscall` 這個指令序列改寫成跳到 trampoline，而 `syscall()` 函式的指令序列不符合。用 `--systrap-disable-syscall-patching` 關掉改寫後，`getppid()` 也變成 1.90 µs（[對照測試](results/2026-12-03-ablation-probe/README.md)）。
4. **兩個 platform 各有擅長，沒有哪一個全面比較快。** KVM platform 在 `getppid()`（392 ns 對 746 ns）、`mmap` + `munmap`（11.5 µs 對 21.8 µs）、nginx keep-alive（26.3K 對 11.1K req/s）較快。systrap 在寫入新 page（每個 page 1.80 µs 對 5.76 µs）、bind mount 上的 open + close（4.56 µs 對 14.9 µs）、`fio` 隨機讀取（430K 對 89.1K IOPS）較快。
5. **檔案 metadata 是 gVisor 改善最多的地方。** bind mount 上的 open + close 是 runc 的 5.8 倍（systrap）。關掉 directfs、改回透過 Gofer 之後是 85.4 µs，約 runc 的 109 倍（[對照測試](results/2026-12-03-ablation-probe/README.md)）。
6. **檔案讀寫看區塊大小。** `fio` 循序讀寫 1 MiB，gVisor 有 runc 的 77% 到 88%。隨機讀寫 4 KiB 只剩 32% 到 36%（systrap）或 7% 到 8%（KVM）。
7. **網路是 gVisor 最弱的一項。** `iperf3` 吞吐量是 runc 的 30% 到 57%。nginx keep-alive 的 request 數是 runc 的 9%（systrap）或 21%（KVM），p99 延遲從 0.83 ms 變成 26.4 ms（systrap）或 5.1 ms（KVM）。
8. **啟動與記憶體，gVisor 接近 runc，Kata 差一個量級。** `docker run` 從下指令到結束：runc 493 ms，gVisor 478 到 496 ms，Kata 3.36 s。閒置容器在 host 上占用的記憶體：runc 11.9 MiB，gVisor 55.6 MiB（Sentry 約 34、Gofer 約 11、containerd shim 約 11），Kata 249 MiB（QEMU 約 221）。
9. **Kata 的強弱項和 gVisor 相反。** guest 內部就能完成的操作比 runc 還快：`getppid()` 44.1 ns、tmpfs 上的 open + close 310 ns。要碰到 host 檔案的操作最慢：bind mount 上的 open + close 82.8 µs，是 runc 的 106 倍；`fio` 隨機寫入是 runc 的 3%。

### 和 2019 年的論文對照

論文的數字見「先前研究的數字」。兩邊的硬體、kernel 與量測程式都不同，只能比相對於 runc 的倍數，而且只能看量級。

| 項目 | 論文（2019，KVM platform，裸機） | 我們（2026，巢狀虛擬化） |
|---|---|---|
| System call | 2.2 倍（`gettimeofday`） | KVM 5.3 倍、systrap 10 倍（`getppid`） |
| open + close，Sentry 內部的 tmpfs | 12 倍 | KVM 2.5 倍、systrap 3.7 倍 |
| open + close，host 上的檔案 | 216 倍（external tmpfs，經過 Gofer） | KVM 19 倍、systrap 5.8 倍（bind mount，directfs）；關掉 directfs 後 systrap 109 倍 |
| 啟動 | gVisor 比 runc 慢 10%（1.117 s 對 1.014 s） | 沒有差別（0.48 s 對 0.49 s） |
| 網路吞吐量 | runc 的 34%（`wget` 下載 1 GB） | runc 的 30% 到 57%（`iperf3`） |

### 還沒驗證的解釋

以下是我們對結果的推測，引用時請標明未驗證。前兩項在 12/8 的 host system call 統計裡確認了路徑，原因的最後一步仍未驗證。

- KVM platform 在 page fault 與 host 檔案操作上比 systrap 慢，是因為這些操作會造成 VM exit，而我們在巢狀虛擬化下執行，VM exit 特別貴。已確認的部分：每個需要 host 的檔案操作，KVM platform 都多一次 `ioctl(KVM_RUN)`，也就是離開 guest mode 再進去一次。未驗證的部分：這一次來回在巢狀虛擬化下特別貴，沒有裸機可以比較。gVisor 的 [Releasing Systrap](https://gvisor.dev/blog/2023/04/28/systrap-release/) 提到 KVM platform 在巢狀虛擬化下效能會明顯受影響，但沒有給數字。
- Kata 在 host 檔案上慢，是因為每個操作都要經過 virtiofs 到 host 上的 virtiofsd。已確認的部分：每次 open + close，host 上的 virtiofsd 要做 13.5 次 system call。未驗證的部分：時間是不是花在這裡。
- Kata 的 system call 比 runc 快，是因為兩邊的 kernel 設定不同。已確認的部分：Kata guest kernel 的 `/sys/devices/system/cpu/vulnerabilities/` 顯示 Spectre 類的緩解措施都沒開（`Vulnerable`），WSL 的 kernel 則開著 Enhanced IBRS 等；Kata 預設不在 guest 內套用 seccomp（`disable_guest_seccomp = true`），而 runc 的容器有 Docker 預設的 seccomp profile。拿掉 seccomp profile 後 runc 的 `getppid()` 約 65 ns（非正式量測，沒有留下紀錄），所以 seccomp 只能解釋一小部分。
- 關掉 directfs 不影響 image rootfs 上的 open + close，是因為 root mount 預設的 `--file-access=exclusive` 讓 Sentry 可以快取。

### 量測的限制

- 所有 runtime 都在 WSL2 這台 VM 裡執行，`runsc-kvm` 與 `kata` 是巢狀虛擬化。換成裸機，這兩者的數字預期會比較好。
- 量測在筆電上進行，Windows 的背景負載沒有隔離。兩輪完整量測（另一輪是修正 system call 測試前的試跑，沒有放進 repo）的中位數很接近，但每個指標只重複 3 到 20 次。
- Kata 的容器在 guest 內看到 3 個 CPU（Kata 預設給 guest 1 個 vCPU，再加上 `--cpus 2`），其他 runtime 是 2 個 CPU 的時間配額。
- 啟動時間包含 Docker 與 containerd 自己的時間。runc 也要 0.49 秒，gVisor 建立 sandbox 的成本可能被這段時間蓋過。
- `fio` 讀寫的是 host page cache 裡的 256 MiB 檔案，量的是 I/O 路徑，不代表磁碟效能。
- 網路測試的兩端在同一台機器上，沒有經過實體網卡。

## Profiling 結果（2026-12-08）

### 設定對照

把 gVisor systrap 的功能一次關掉一個，和同一輪的預設值比。說明在 [`results/2026-12-08-ablation/README.md`](results/2026-12-08-ablation/README.md)，完整數字在同一個資料夾的 `summary.md`。

![關掉各功能後相對於預設值的成本倍數](results/2026-12-08-ablation/figures/ablation.png)

| 關掉的功能 | 變化最大的指標 | 沒有變的 |
|---|---|---|
| syscall patching | `getppid()` 741 ns 變 1.92 µs（2.6 倍）；`fio` 隨機讀寫剩 64% 到 68% | nginx、`iperf3` |
| directfs | bind mount 上 open + close 4.50 µs 變 83.9 µs（19 倍） | 已開啟檔案的讀寫（`fio`）、rootfs、tmpfs |
| rootfs overlay | rootfs 上建檔刪檔 22.7 µs 變 36.1 µs（1.6 倍）；開既有的檔案反而從 6.93 µs 變 2.97 µs | 其餘指標 |
| netstack | `iperf3` 快 1.6 到 2.3 倍；nginx keep-alive 10.9K 變 20.6K req/s（1.9 倍） | 檔案、system call |

最重要的一點：換成 host 的網路堆疊後，nginx 仍然只有 runc 的 16%。第一輪把 nginx 的差距歸因於 netstack，只對了一部分；剩下的差距來自哪裡還沒有驗證。

### Host system call 統計

說明在 [`results/2026-12-08-host-syscalls/README.md`](results/2026-12-08-host-syscalls/README.md)。表中是程式每做一次操作，host kernel 收到幾次 system call。

| 程式做的事 | runc | gVisor systrap | gVisor KVM | Kata |
|---|---|---|---|---|
| 一次 `getppid` | 1 | 0.27（都是改寫不到的呼叫） | 0.001 | 0.0001 |
| 一次 open + close，bind mount | 2 | 2.1 | 5.1 | 13.5 |
| 一次 4 KiB 的 `pread`，bind mount | 1 | 1.05 | 4.1 | 0.12 |

- runc 的容器發幾次 system call，host 就收到幾次。gVisor 與 Kata 的容器呼叫了幾百萬次 `getppid`，host 一次都沒有收到這個 system call。
- systrap 改寫過的 system call 完全不進 host kernel。改寫不到的，每次讓 host 多處理一個 signal（一次 `rt_sigreturn`），這就是 746 ns 和 1.91 µs 的差別。
- 關掉 directfs 後，每次 open + close 在 host 上從 2 次 system call 變成 15 次。
- KVM platform 每個需要 host 的操作都多一次 `ioctl(KVM_RUN)`。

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
bash setup/04_ablation_runtimes.sh   # 設定對照用的 runsc-nopatch 等四個 runtime
bash setup/05_tracing.sh             # bpftrace，host system call 統計用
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

## 先前研究的數字

Young et al.（HotCloud '19）是最常被引用的 gVisor 效能研究。以下數字已對照論文原文，可以直接引用。

| 項目 | 論文的結果 | 出處 |
|---|---|---|
| 環境 | 裸機（CloudLab，2 顆 8 核 Intel E5-2630、128 GB RAM），Ubuntu 16.04（kernel 4.4.0），Docker 18.09.3 | §3 |
| 比較對象 | native、runc、gVisor 的 KVM platform 與 ptrace platform | §3 |
| System call | `gettimeofday`：native 0.22 µs、runc 0.29 µs、gVisor KVM 0.63 µs（Sentry 內部處理），是 runc 的 2.2 倍。需要呼叫 host 時 5.96 µs，需要 Gofer 時 45.5 µs | §3.2、Figure 3 |
| 啟動加結束 | runc 1.014 s、gVisor KVM 1.117 s、gVisor ptrace 1.181 s | §3.1 |
| 記憶體配置 | `malloc` 的配置速率是 native 的 40%，也就是慢 2.5 倍 | §3.3 |
| 網路 | 用 `wget` 下載 1 GB 檔案，gVisor KVM 的吞吐量約為其他系統的 34%，也就是慢 2.8 倍 | §3.4 |
| 檔案 open + close | native 2.04 µs、runc 2.40 µs、Sentry 內部的 tmpfs 28.4 µs（runc 的 12 倍）、經過 Gofer 的 external tmpfs 518 µs（runc 的 216 倍） | §3.5、Figure 6 |

和我們的量測相比要注意三個差異：論文在裸機上量，我們在巢狀虛擬化下量；論文量的是 KVM 與 ptrace platform，現在預設的 systrap 當時還不存在；論文的 external tmpfs 經過以 9P 通訊的 Gofer，現在預設是 directfs。

## 參考資料

- Young et al., *The True Cost of Containing: A gVisor Case Study*, HotCloud '19
- Anjali, Caraza-Harter, Swift, *Blending Containers and Virtual Machines: A Study of Firecracker and gVisor*, VEE '20
- Wang, Du, Liu, *Performance and isolation analysis of RunC, gVisor and Kata Containers runtimes*, Cluster Computing, 2022
- gVisor, [Platform Guide](https://gvisor.dev/docs/architecture_guide/platforms)、[Releasing Systrap](https://gvisor.dev/blog/2023/04/28/systrap-release/)、[Rootfs Overlay](https://gvisor.dev/blog/2023/05/08/rootfs-overlay/)
