# gVisor Study

虛擬化技術課程期末專題。我們從五個面向研究 [gVisor](https://gvisor.dev/)：一個以使用者空間 kernel 攔截 system call、藉此隔離容器的 sandbox runtime。

## 目錄

每個子題一個資料夾，由負責的組員維護。

| 資料夾 | 子題 | 狀態 |
|---|---|---|
| [`benchmark/`](benchmark/) | gVisor benchmarking / profiling，與其他 secure container runtime 比較 | 進行中 |
| `roadmap/` | gVisor 目前的方向和進度 | 待建立 |
| `ai-llm/` | gVisor 在 AI / LLM 的應用 | 待建立 |
| `improvements/` | gVisor 可以進步的方向 | 待建立 |
| `security/` | gVisor 攻防 | 待建立 |

各子題的進度與可引用的結論寫在該資料夾的 `STATUS.md`。

## AI 工具使用說明

課程要求說明 AI 工具的使用方式。

- 各子題在自己的資料夾內記錄 AI 做了什麼、組員決定和驗證了什麼，例如 [`benchmark/AI_USAGE.md`](benchmark/AI_USAGE.md)。
- 組員各自使用的 AI 助理透過 repo 內的檔案交換資訊，規則寫在 [`AGENTS.md`](AGENTS.md)。
