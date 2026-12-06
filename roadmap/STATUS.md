# gVisor 介紹與目前方向：狀態

最後更新：2026-12-06

## 可以引用的結論

- `runsc` 建立 sandbox，由 Sentry 在使用者空間處理應用程式的 system call。預設 systrap 負責攔截，directfs 可減少存取容器掛載點時與 Gofer 的往返。[架構筆記](README.md#gvisor-如何隔離容器)。
- restore 背景載入時，急用頁可能排在無關讀取之後。我們的 gVisor patch 修正此等待：無關讀取 100 ms 時，等待從 102.9 ms 降到 15.6 µs（micro-benchmark，各 24 次）。整體 agent restore 無顯著差異，因該 workload 從未發生等待。Patch 尚未送交上游。[結果說明](results/2026-11-14-restore-demand/README.md)。
- 官方 roadmap 涵蓋效能、Linux 相容性、測試與工具、容器整合。近期公開進展包括 checkpoint/restore 的背景載入、systemd 支援，以及 Kubernetes 上的 agent session 整合。[進展與原始來源](README.md#目前方向與進展)。

## 進行中

- 三張投影片與約兩分鐘的講稿已改版：原第 2 張 directfs 例子交給 benchmark 子題，第 3 張改講我們的 restore patch。待報告者試講確認時間。[12/8 講稿](presentation/2026-12-08.md)。

## 需要其他子題提供

- 目前無。

## 可以提供給其他子題

- [架構對照表](README.md#gvisor-如何隔離容器)可用於交代 runc、gVisor 與 VM 型容器的 system call 路徑。講稿末段可銜接 benchmark 子題。
