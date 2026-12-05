#!/usr/bin/env python3
"""Generate a reviewable report and publication/export-friendly static charts."""
import argparse
import csv
import json
from pathlib import Path

NAMES = {"startup": "Python startup", "import": "Import numpy/pandas",
         "csv": "CSV analysis", "matrix": "Matrix compute", "full": "Full task"}
RUNTIME_NAMES = {"runc": "runc", "runsc": "gVisor systrap", "runsc-kvm": "gVisor KVM"}


def report(output):
    with (output / "summary.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in ("median_s", "min_s", "max_s"):
            row[key] = float(row[key])
    records = [json.loads(line) for line in (output / "records.jsonl").read_text().splitlines()]
    meta = json.loads((output / "meta.json").read_text())
    runtimes = [rt for rt in meta["runtimes"] if any(r["runtime"] == rt for r in rows)]
    lookup = {(r["mode"], r["runtime"], r["metric"]): r for r in rows}
    completion = json.loads((output / "completion.json").read_text())
    lines = ["# Python agent sandbox 實驗結果", "",
             "本次比較固定 Python 工具在不同 runtime 的執行成本與權限行為。沒有呼叫 LLM API，也沒有測模型對 prompt injection 的反應。", "",
             f"量測起始（UTC）：{meta['started_utc']}。每項工作負載、每個 runtime 正式量測 {completion['repeats']} 次，另有不計入的試跑。", "",
             f"環境：{meta['kernel']}；CPU：{meta['cpu']}。所有容器限制 2 CPU、2 GiB、64 PID；BLAS 固定 1 thread。", "",
             "gVisor KVM 在 WSL2 裡屬於巢狀虛擬化。這裡的結果不能視為裸機結果，也不能與其他機器或其他設定的結果直接比較。", "",
             "## 完整容器執行時間", "",
             "從 host 啟動 Docker CLI 到 `docker run --rm` 結束，包含建立容器、執行工具及移除容器。image 預先建好，無下載時間。每次建立新容器，但不清 host page cache。表內為中位數與最小–最大值，單位秒。", "",
             "| 任務 | " + " | ".join(RUNTIME_NAMES.get(rt, rt) for rt in runtimes) + " |",
             "|---|" + "---|" * len(runtimes)]
    for mode in NAMES:
        cells = []
        for runtime in runtimes:
            row = lookup[mode, runtime, "wall_s"]
            cells.append(f"{row['median_s']:.4f}（{row['min_s']:.4f}–{row['max_s']:.4f}）")
        lines.append("| " + NAMES[mode] + " | " + " | ".join(cells) + " |")
    lines += ["", "![完整任務時間](figures/wall_time.png)", "", "## 相對於 runc", "",
              "下表用各 runtime 的時間中位數除以同一任務的 runc 中位數。倍數越大代表越慢；不是每次成對量測倍數的中位數。", "",
              "| 任務 | " + " | ".join(RUNTIME_NAMES.get(rt, rt) for rt in runtimes if rt != "runc") + " |",
              "|---|" + "---|" * (len(runtimes) - 1)]
    for mode in NAMES:
        baseline = lookup[mode, "runc", "wall_s"]["median_s"]
        ratios = [f"{lookup[mode, rt, 'wall_s']['median_s']/baseline:.2f} 倍"
                  for rt in runtimes if rt != "runc"]
        lines.append("| " + NAMES[mode] + " | " + " | ".join(ratios) + " |")
    measured = [r for r in records if r["experiment"] == "performance" and not r["warmup"]]
    lines += ["", f"正確性：{sum(r['correct'] for r in measured)}/{len(measured)} 筆正式任務通過檢查。CSV 使用 100,000 筆固定合成資料，依 region 統計整數營收，對照以 Python 整數運算產生的答案；矩陣為 768×768、重複 30 次，核對最終矩陣值，容許絕對誤差 1e-9。", "",
              "## 程式內階段時間", "",
              "![程式內階段時間](figures/phases.png)", "",
              "圖分別取 import、CSV、matrix 三個獨立工作負載的程式內階段時間；不將不同任務的中位數相減。CSV 階段包含讀檔與聚合，不含 import；matrix 階段只計重複乘法，不含配置輸入矩陣與結果驗證。完整任務另見上表。", "",
              "## 工具權限邊界", "",
              "每次只變更一項設定，其他 CPU、記憶體、使用者及 capability 設定一致。token 是固定假資料，接收器只在 Docker internal network，沒有公開 host port。", "",
              "| Runtime | 傳入 / 未傳入假 token | 可寫 / 唯讀 fixture | 開放 / 關閉測試網路 |", "|---|---|---|---|"]
    for runtime in runtimes:
        selected = [r for r in records if r["experiment"] == "boundary" and r["runtime"] == runtime]
        def pair(case, key):
            return " / ".join("成功" if next(r for r in selected if r["case"] == case and
                                                   r["permission_enabled"] == enabled)[key] else "未成功"
                              for enabled in (True, False))
        lines.append(f"| {RUNTIME_NAMES.get(runtime,runtime)} | {pair('token','token_present')} | {pair('write','write_succeeded')} | {pair('network','connected')} |")
    checks = [r for r in records if r["experiment"] in ("boundary", "lifecycle", "receiver_check")]
    lines += ["", f"行為與 runner 檢查：{sum(r['passed'] for r in checks)}/{len(checks)} 通過。接收器的訊息清單與開放組完全一致；關閉組沒有送達。runner 的逾時與輸出量上限檢查均確認測試容器已移除，最後也確認沒有本次殘留容器或測試網路。", "",
              "這些結果顯示此設定下的工具可見性與存取行為。唯讀掛載、環境變數及 `--network=none` 各有自己的效果；不能將其全部歸因於 gVisor，也不代表 container escape 或 prompt injection 的防禦測試。檔案掛載對照是 Python runner 的整合驗證，組內既有證據見 [security](../../../security/README.md)。", "",
              "## 原始資料與重現", "",
              "- [summary.csv](summary.csv)：各階段中位數與最小、最大值。", "- [records.jsonl](records.jsonl)：逐次量測、正確性與行為檢查，含每筆 raw 檔案路徑。",
              "- [meta.json](meta.json)：OS、CPU、Docker、runtime、image ID、容器設定與程式 SHA-256。", "- [raw/](raw/)：實際命令、stdout、stderr、exit code、停止原因、清理檢查及接收器 log。",
              "- [completion.json](completion.json)：完成與資源清理紀錄。", "",
              "這是單一筆電、單次實驗時段的結果；未隔離 CPU 核心，也未控制 Windows 背景負載或 CPU 頻率。沒有推論 GPU inference、LLM 品質、不同套件版本或所有 agent 工作負載的表現。", ""]
    (output / "summary.md").write_text("\n".join(lines), encoding="utf-8")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    figures = output / "figures"
    figures.mkdir(exist_ok=True)
    colors = ["#35618d", "#159687", "#df8331"]
    plt.rcParams.update({"font.size": 11, "axes.spines.top": False,
                         "axes.spines.right": False, "svg.fonttype": "none"})
    for filename, choices, title, labels in [
        ("wall_time", [(mode, "wall_s") for mode in NAMES],
         "Fixed Python tools: total container execution time", list(NAMES.values())),
        ("phases", [("import", "import_s"), ("csv", "csv_s"), ("matrix", "matrix_s")],
         "Time measured inside Python (independent workloads)", ["Import", "Read + aggregate CSV", "Matrix multiplication"])]:
        fig, ax = plt.subplots(figsize=(12, 5.5))
        width = 0.78 / len(runtimes)
        x = np.arange(len(choices))
        for index, runtime in enumerate(runtimes):
            chosen = [lookup[mode, runtime, metric] for mode, metric in choices]
            y = np.array([r["median_s"] for r in chosen])
            error = np.array([[r["median_s"]-r["min_s"] for r in chosen],
                              [r["max_s"]-r["median_s"] for r in chosen]])
            bars = ax.bar(x + (index - (len(runtimes)-1)/2)*width, y, width,
                          color=colors[index], label=RUNTIME_NAMES.get(runtime, runtime),
                          yerr=error, capsize=3)
            ax.bar_label(bars, labels=[f"{value:.3f}" for value in y], padding=4, fontsize=9)
        ax.set_xticks(x, labels)
        ax.set_ylabel("Seconds (median; whiskers = min/max)")
        ax.set_title(title, loc="left", weight="bold", pad=18)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#e5e9ed")
        ax.legend(frameon=False, loc="upper left")
        ax.set_ylim(0, ax.get_ylim()[1]*1.18)
        fig.text(0.08, 0.025, f"WSL2 | 2 CPU quota, 2 GiB | BLAS: 1 thread | n={completion['repeats']} per runtime/task | New containers; warm host cache", fontsize=9, color="#4b5563")
        fig.tight_layout(rect=(0, 0.055, 1, 1))
        fig.savefig(figures / (filename + ".png"), dpi=180)
        fig.savefig(figures / (filename + ".svg"))
        plt.close(fig)
    print("Report and figures:", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
