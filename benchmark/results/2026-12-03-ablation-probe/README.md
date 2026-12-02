# 設定對照的初步測試（2026-12-03）

把 gVisor 的單一功能關掉，看 [第一輪結果](../2026-12-03-round1/summary.md) 裡的兩個數字會怎麼變。每個組合跑 3 次、每次 2 秒，是為了確認解釋是否成立；完整的設定對照會用 `run/bench.py` 另外跑。

產生方式：[`probe.sh`](probe.sh)，原始輸出：[`output.txt`](output.txt)。額外的 runtime 由 [`setup/04_ablation_runtimes.sh`](../../setup/04_ablation_runtimes.sh) 註冊。

## System call：關掉 syscall patching

`runsc-nopatch` 是加上 `--systrap-disable-syscall-patching` 的 gVisor systrap。數字是 3 次的中位數。

| | `getppid()` | `syscall(SYS_getppid)` |
|---|---|---|
| gVisor systrap（預設） | 733 ns | 1.89 µs |
| gVisor systrap，關掉 patching | 1.90 µs | 1.90 µs |

`getppid()` 編譯後是 `mov $0x6e,%eax; syscall`，`syscall()` 則是把號碼放在暫存器傳進來（反組譯確認過）。systrap 預設會把前一種指令序列改寫成跳到 trampoline；改寫不到的 `syscall` 指令，以及關掉改寫之後的所有 system call，都是 1.9 µs。所以這個改寫讓 system call 快了約 2.6 倍。

## 檔案：關掉 directfs

`runsc-nodirectfs` 是加上 `--directfs=false` 的 gVisor systrap，檔案操作改成透過 Gofer 行程。

| | open + close，bind mount | 建立＋寫 4 KiB＋刪除，bind mount | open + close，image rootfs |
|---|---|---|---|
| gVisor systrap（預設） | 4.54 µs | 32.5 µs | 6.96 µs |
| gVisor systrap，關掉 directfs | 85.4 µs | 302 µs | 6.93 µs |

第一輪量到 runc 在 bind mount 上的 open + close 是 785 ns，所以關掉 directfs 之後 gVisor 是 runc 的約 109 倍，開著是 5.8 倍。

image rootfs 上的 open + close 不受影響。可能的原因是 root mount 預設的 `--file-access=exclusive` 讓 Sentry 可以快取，不必每次問 Gofer。這個解釋未驗證。
