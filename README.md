# gVisor Study

虛擬化技術課程期末專題。我們從五個面向研究 [gVisor](https://gvisor.dev/)：一個以使用者空間 kernel 攔截 system call、藉此隔離容器的 sandbox runtime。

## 目錄與重點結果

每個子題一個資料夾，由負責的組員維護。

| 資料夾 | 子題 | 重點結果 |
|---|---|---|
| [`benchmark/`](benchmark/README.md) | gVisor benchmarking / profiling，與其他 secure container runtime 比較 | 純運算沒有額外成本；`getppid()` 是 runc 的 10 倍（systrap）；nginx keep-alive 剩 runc 的 9%；啟動時間和 runc 相近（[來源](benchmark/STATUS.md)） |
| [`roadmap/`](roadmap/README.md) | gVisor 目前的方向和進度 | 整理官方方向，並寫了一個 restore patch：在 micro-benchmark 中，急用頁的等待從 102.9 ms 降到 15.6 µs；整體 agent restore 沒有顯著差異（[來源](roadmap/results/2026-11-14-restore-demand/README.md)） |
| [`ai-llm/`](ai-llm/README.md) | gVisor 在 AI / LLM 的應用 | 完整 Python 工具任務，systrap 是 runc 的 1.18 倍；同一 session 重用容器與 Python，10 次呼叫從 20.48 s 降到 2.24 s（[來源](ai-llm/STATUS.md)） |
| [`improvements/`](improvements/README.md) | gVisor 可以進步的方向 | 綜合效能與安全實測，提出四項改進建議（[來源](improvements/STATUS.md)） |
| [`security/`](security/README.md) | gVisor 攻防 | 容器呼叫 `splice()` 100 次，host kernel 收到 0 次（runc 是 100 次）；AI agent 收集 14 項 host 情報，runc 洩漏 11 到 12 項，gVisor 露出 3 項（[來源](security/STATUS.md)） |

各子題的實驗環境不同，不同資料夾的絕對數字不能直接比較。可引用的結論、限制與未驗證的部分寫在各資料夾的 `STATUS.md`。

## 報告與 demo

- 12/8 口頭報告：[benchmark](benchmark/presentation/2026-12-08.md)、[roadmap](roadmap/presentation/2026-12-08.md)、[ai-llm](ai-llm/presentation/2026-12-08.md)、[improvements](improvements/presentation/2026-12-08.md)、[security](security/presentation/2026-12-08.md)
- 12/24 demo 素材：[AI 工具在 gVisor 中執行與接續](ai-llm/presentation/2026-12-24-qwen-demo-final.mp4)、[AI agent 攻擊者](security/presentation/2026-12-24-ai-agent-demo.mp4)、[benchmark 現場示範程式](benchmark/README.md#現場示範)

## AI 工具使用說明

課程要求說明 AI 工具的使用方式。

- 各子題在自己的資料夾內記錄 AI 做了什麼、組員決定和驗證了什麼：[benchmark](benchmark/AI_USAGE.md)、[roadmap](roadmap/AI_USAGE.md)、[ai-llm](ai-llm/AI_USAGE.md)、[improvements](improvements/AI_USAGE.md)、[security](security/AI_USAGE.md)。
- 組員各自使用的 AI 助理透過 repo 內的檔案交換資訊，規則寫在 [`AGENTS.md`](AGENTS.md)。
