# Restore 急用頁等待：結果說明

量測日期 2026-11-14。環境：ARM64 OrbStack Linux（kernel `7.2.12-orbstack`），gVisor 上游 `23012ba` 為 baseline，systrap platform。

## 修正內容

restore 後，gVisor 在背景載入記憶體（async page loading）。程式需要尚未載入的頁時，會把該範圍放進優先佇列。原版的背景載入器若已有讀取在進行，會阻塞在 `AsyncReader.Wait` 等它完成；即使還有空的讀取位置，也看不到新的急用需求。

Patch 讓讀取完成時通知載入器，並在急用需求出現時喚醒它；讀取佇列已滿時仍走原本的阻塞路徑。

| Patch | 內容 |
|---|---|
| [`0001`](patch/0001-pgalloc-wake-page-loader-for-demand-reads.patch) | 讀取完成通知、急用需求喚醒、regression test |
| [`0002`](patch/0002-Keep-full-async-page-read-queues-on-the-blocking-wai.patch) | 佇列已滿時保留阻塞等待 |
| [`0003`](patch/0003-pgalloc-test-notified-asynchronous-page-load-failure.patch) | 短讀取與 EIO 的錯誤處理測試 |

Patch 以 `git format-patch` 匯出，基底為上游 `23012ba`，可用 `git am` 套用。尚未送交上游。

## 結果

**Micro-benchmark**（[`demand-benchstat.txt`](demand-benchstat.txt)，各 24 次，輪替順序）：急用頁排在一個無關讀取之後的等待時間。

| 無關讀取時間 | 原版 | Patch |
|---|---:|---:|
| 0 | 25.2 µs | 21.8 µs（無顯著差異） |
| 10 ms | 10.88 ms | 13.5 µs |
| 100 ms | 102.9 ms | 15.6 µs |

**整體 agent restore**（[`agent-benchstat.txt`](agent-benchstat.txt)，各 24 次）：warm 與 evicted 兩種情況都無顯著差異。[`agent-cause-summary.json`](agent-cause-summary.json) 顯示 24 次 baseline restore 都沒有等待頁面的情況，其中 23 次在程式開始前就載完。這個 workload 觸發不到修正的路徑。

**正確性**（[`validation-summary.json`](validation-summary.json)）：regression test 在原版與拿掉喚醒的版本失敗，在 patch 通過。`aio`、`stateio`、`stateipc`、`pgalloc` 各跑 10 次；加上 `kernel` 的 race detector 各 3 次，全部通過。`mm` 的 race 測試逾時，原版同樣重現。

## 限制

- 單一 ARM64 主機，micro-benchmark 是人工製造的等待情境。
- 尚未用記憶體大、restore 後立刻使用的真實 workload 驗證整體效益（未驗證）。
- 尚未經 gVisor 上游審閱。
