# gVisor 介紹與目前方向

資料查核至 2026-12-03。12/8 報告的投影片內容與講稿見 [報告草稿](presentation/2026-12-08.md)。

## gVisor 如何隔離容器

一般容器以 Linux namespaces、cgroups 等機制隔離程序，但應用程式的 system call 仍由 host kernel 處理。使用 gVisor 時，OCI runtime `runsc` 建立 sandbox，由以 Go 撰寫的使用者空間 kernel **Sentry** 實作大部分 Linux system call。Sentry 在受限環境中執行，需要 host 資源時才透過受控介面取得。這縮小了應用程式能直接觸及的 host kernel 介面。[官方架構導覽](https://gvisor.dev/docs/architecture_guide/intro/)、[安全模型](https://gvisor.dev/docs/architecture_guide/security/)。

| 執行環境 | 應用程式的 system call 由誰處理 |
|---|---|
| 一般容器（runc） | Host Linux kernel |
| gVisor（runsc） | 使用者空間的 Sentry |
| VM 型容器（例如 Kata Containers） | VM 內的 guest Linux kernel |

**Platform** 決定 Sentry 如何攔截 system call。預設的 systrap 利用 Linux `seccomp-bpf`，不需硬體虛擬化。KVM platform 使用硬體虛擬化，Linux 介面仍由 Sentry 實作。檔案存取方面，**Gofer** 在 sandbox 外協助設定容器檔案系統。預設的 **directfs** 讓 Sentry 使用 Gofer 提供的 file descriptor 存取容器掛載點，省下部分跨行程呼叫。[Platform Guide](https://gvisor.dev/docs/architecture_guide/platforms/)、[Directfs](https://gvisor.dev/blog/2023/06/27/directfs/)。

Sentry 必須自行支援應用程式所需的 Linux API，因此部分行為與原生 Linux 不同。額外的攔截與 I/O 路徑也會增加部分操作的成本，影響依工作負載而異。[Compatibility](https://gvisor.dev/docs/user_guide/compatibility/)、[Performance Guide](https://gvisor.dev/docs/architecture_guide/performance/)。

## 目前方向與進展

官方 roadmap 有四個長期重點：效能、Linux 相容性、測試與工具、容器生態系整合。官方首頁現在把 AI agent 的隔離執行放在前面。從這些公開資料來看，近期的一項重點是讓大量短暫或間歇執行的 agent sandbox 能共用主機資源，並在需要時恢復工作。[官方 roadmap](https://gvisor.dev/roadmap/)、[gVisor 首頁](https://gvisor.dev/)。

| 方向 | 2026 年的進展 | 對使用者的影響 |
|---|---|---|
| 更快恢復 sandbox | 11 月的上游說明整理了分離記憶體快照與背景載入。程式可以在部分記憶體仍在載入時恢復執行。[Checkpoint/restore 更新](https://gvisor.dev/blog/2026/11/12/checkpoint-restore/) | 可以重用已完成初始化的環境。恢復後若立刻讀取尚未載入的頁面，仍會等候 I/O。 |
| 擴大 Linux 相容性 | 9 月公布可在 gVisor 內執行 systemd，涉及 cgroups v2、新的 mount API、pidfds 等支援。[systemd 更新](https://gvisor.dev/blog/2026/09/17/systemd-in-gvisor/) | Sandbox 可以承載需要 service manager 的開發環境。 |
| 整合 agent 基礎設施 | 11 月的 Agent Substrate 公告說明如何在 Kubernetes worker Pod 之間管理 session，讓閒置的 agent 環境可 checkpoint 並在稍後恢復。[gVisor 首頁](https://gvisor.dev/)、[NVIDIA 工程公告](https://developer.nvidia.com/blog/agent-substrate-advancing-kubernetes-for-agents-at-scale/) | 用戶可以在 Kubernetes 裡管理多個間歇工作的 agent 環境。 |

治理方面，gVisor 已是 CNCF Sandbox 專案。10 月的捐贈公告說明專案朝 maintainer 主導的治理模式轉移。[CNCF 專案頁](https://www.cncf.io/projects/gvisor/)、[捐贈公告](https://gvisor.dev/blog/2026/10/02/gvisor-cncf/)。
