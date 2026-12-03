# gVisor 介紹與目前方向：狀態

最後更新：2026-12-03

## 可以引用的結論

- `runsc` 建立 sandbox，由 Sentry 在使用者空間處理應用程式的 system call。預設 systrap 負責攔截，directfs 可減少存取容器掛載點時與 Gofer 的往返。[架構筆記](README.md#gvisor-如何隔離容器)。
- 官方 roadmap 涵蓋效能、Linux 相容性、測試與工具、容器整合。近期公開進展包括 checkpoint/restore 的背景載入、systemd 支援，以及 Kubernetes 上的 agent session 整合。[進展與原始來源](README.md#目前方向與進展)。

## 進行中

- 三張投影片與約兩分鐘的講稿已起草，待報告者試講確認時間。[12/8 講稿](presentation/2026-12-08.md)。

## 需要其他子題提供

- 目前無。

## 可以提供給其他子題

- [架構對照表](README.md#gvisor-如何隔離容器)可用於交代 runc、gVisor 與 VM 型容器的 system call 路徑。講稿末段可銜接 benchmark 子題。
