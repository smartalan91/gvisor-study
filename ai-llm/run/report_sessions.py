#!/usr/bin/env python3
"""Validate raw session records and generate the report and plots."""
import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from session_reuse import CALLS, EXPECTED, MODES, RUNTIMES

LABELS = {
    "new-container": "New container and Python",
    "reuse-container": "Reuse container only",
    "reuse-python": "Reuse container and Python",
}
RUNTIME_NAMES = {"runc": "runc", "runsc": "gVisor systrap"}
POINTS = (1, 2, 5, CALLS)


def median(values):
    return statistics.median(values)


def validate(output):
    meta = json.loads((output / "meta.json").read_text())
    completion = json.loads((output / "completion.json").read_text())
    records = [json.loads(line) for line in (output / "sessions.jsonl").read_text().splitlines()]
    root = Path(__file__).resolve().parents[1]
    for name, expected in meta["source_sha256"].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == expected, name
    conditions = {(rt, mode) for rt in RUNTIMES for mode in MODES}
    groups = {}
    for record in records:
        block = record["round"]
        calls = record["calls"]
        assert 0 <= block <= meta["blocks"] and record["warmup"] == (block == 0)
        assert len(calls) == (CALLS if block else 2)
        key = block, record["runtime"], record["mode"]
        assert key not in groups
        groups[key] = record
        times = [call["response_since_session_start_s"] for call in calls]
        assert times == sorted(set(times)) and 0 < times[0] < times[-1] <= record["session_total_s"]
        for index, call in enumerate(calls, start=1):
            assert call["request"] == index and call["correct"] and call["csv_answer"] == EXPECTED
            assert call["versions"] == {"numpy": "2.2.6", "pandas": "2.2.3"}
            assert all(value >= 0 for value in call["phases"].values())
    blocks = meta["blocks"]
    for index in range(blocks + 1):
        rows = [r for r in records if r["round"] == index]
        assert {(r["runtime"], r["mode"]) for r in rows} == conditions
        assert sorted(r["position"] for r in rows) == list(range(1, len(conditions) + 1))
    for rt, mode in conditions:
        positions = Counter(groups[b, rt, mode]["position"] for b in range(1, blocks + 1))
        assert positions == {i: blocks // len(conditions) for i in range(1, len(conditions) + 1)}
    assert completion["formal_sessions"] == blocks * len(conditions)
    assert completion["formal_calls"] == blocks * len(conditions) * CALLS
    assert completion["no_residual_containers"]
    return meta, completion, groups


def report(output):
    meta, completion, groups = validate(output)
    blocks = range(1, meta["blocks"] + 1)
    details = {}
    for rt in RUNTIMES:
        details[rt] = {}
        base_totals = [groups[b, rt, MODES[0]]["session_total_s"] for b in blocks]
        for mode in MODES:
            rows = [groups[b, rt, mode] for b in blocks]
            totals = [r["session_total_s"] for r in rows]
            paired_savings = [1 - new / base for new, base in zip(totals, base_totals)]
            details[rt][mode] = {
                "total_s": median(totals), "min_s": min(totals), "max_s": max(totals),
                "paired_savings": median(paired_savings),
                "paired_savings_range": [min(paired_savings), max(paired_savings)],
                "first_import_s": median(r["calls"][0]["phases"]["import_s"] for r in rows),
                "later_import_s": median(median(c["phases"]["import_s"] for c in r["calls"][1:])
                                         for r in rows),
                "response_s": {
                    str(count): median(r["calls"][count - 1]["response_since_session_start_s"]
                                       for r in rows) for count in POINTS
                },
            }
    comparisons = {}
    for rt in RUNTIMES:
        for before_mode, after_mode in zip(MODES, MODES[1:]):
            before = [groups[b, rt, before_mode]["session_total_s"] for b in blocks]
            after = [groups[b, rt, after_mode]["session_total_s"] for b in blocks]
            changes = [a - b for a, b in zip(before, after)]
            ratios = [1 - b / a for a, b in zip(before, after)]
            comparisons[rt, before_mode, after_mode] = {
                "seconds_saved": median(changes),
                "seconds_range": [min(changes), max(changes)],
                "fraction_saved": median(ratios),
            }
    (output / "metrics.json").write_text(json.dumps(details, indent=2) + "\n")
    paired = {"/".join(key): value for key, value in comparisons.items()}
    (output / "paired_comparisons.json").write_text(json.dumps(paired, indent=2) + "\n")

    text = [
        "# AI agent 連續工具呼叫的環境重用實驗", "",
        f"正式量測 {completion['formal_sessions']} 個 session、{completion['formal_calls']} 次工具呼叫，全部得到預期的營收答案。",
        "使用與首輪相同的 image ID 與 100,000 筆合成銷售資料，容器皆限制 2 CPU、2 GiB、64 PID，關閉網路。整輪在同一台 WSL2 筆電的離線模式完成。",
        "", "## 每次重建與兩種重用", "",
        "A 每次新建容器與 Python。B 同一容器每次啟動子 Python。C 同一容器與同一 Python 程序處理所有請求。三組使用同一個簡單的 stdin/stdout 協定。A 和 B 使用同一個子程序路徑，B 和 C 的差異包含程序啟動、程序間通訊與保留 Python 狀態。",
        "", "每組先試跑 2 次呼叫。正式組每個 session 連做 10 次，六種條件每輪各做一次，輪換順序使每個條件在每個位置出現相同次數。總時間從建立首個容器前到最後的 Docker client 結束，包含結束容器的成本。", "",
        "| Runtime | 執行方式 | 10 次總耗時中位數（min–max） | 同輪與 A 比的省時比例中位數 |",
        "|---|---|---:|---:|",
    ]
    for rt in RUNTIMES:
        for mode in MODES:
            item = details[rt][mode]
            text.append(f"| {RUNTIME_NAMES[rt]} | {LABELS[mode]} | {item['total_s']:.2f} s "
                        f"（{item['min_s']:.2f}–{item['max_s']:.2f}） | {item['paired_savings']:.1%} |")
    text += [
        "", "| Runtime | A → B 每輪省下時間中位數 | B → C 每輪省下時間中位數 |",
        "|---|---:|---:|",
    ]
    for rt in RUNTIMES:
        savings = []
        for before_mode, after_mode in zip(MODES, MODES[1:]):
            item = comparisons[rt, before_mode, after_mode]
            lo, hi = item["seconds_range"]
            savings.append(f"{item['seconds_saved']:.2f} s（{lo:.2f}–{hi:.2f}）")
        text.append(f"| {RUNTIME_NAMES[rt]} | {' | '.join(savings)} |")
    text += [
        "", "兩個差值都在同一輪內計算後再取中位數。若範圍跨過 0，代表不是每輪都省時。",
        "", "![累積工具呼叫時間](cumulative.png)", "",
        "圖的時間截止於收到第 N 個答案，與表格中包含結束成本的總時間不同。圖上各點皆取各 session 的中位數。",
        "", "| Runtime | 執行方式 | 第 1 次 import | 第 2–10 次 import |",
        "|---|---|---:|---:|",
    ]
    for rt in RUNTIMES:
        for mode in MODES:
            item = details[rt][mode]
            text.append(f"| {RUNTIME_NAMES[rt]} | {LABELS[mode]} | {item['first_import_s']*1000:.2f} ms "
                        f"| {item['later_import_s']*1000:.3f} ms |")
    text += [
        "", "表中第 2–10 次先取各 session 的中位數，再跨 session 取中位數。每次都重新讀取 CSV、計算與驗證。長駐組可保留已載入的套件，因此其後續 import 計時主要是取用已載入模組的成本。這個比較無法獨立估計底層 system call 或檔案讀取造成多少差異。",
        "", "結果適用於同一 session 連續執行固定 Python 任務。重用會保留程序狀態，跨使用者隔離、閒置的記憶體成本、checkpoint/restore、LLM 回應和 KVM 不在本次比較。主機 page cache 持續保留，未控制 Windows 背景負載。",
        "", "原始資料與驗證見 [sessions.jsonl](sessions.jsonl)、[meta.json](meta.json)、[metrics.json](metrics.json)、[paired_comparisons.json](paired_comparisons.json) 與 [completion.json](completion.json)。",
    ]
    (output / "summary.md").write_text("\n".join(text) + "\n", encoding="utf-8")
    plot(output, details, meta["blocks"])
    print(f"Verified {completion['formal_calls']} calls and generated {output / 'summary.md'}")


def plot(output, details, blocks):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = ("#53647a", "#007f86", "#b35412")
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.4), sharey=True)
    slowest = max(details[rt][mode]["response_s"][str(CALLS)]
                  for rt in RUNTIMES for mode in MODES)
    for ax, rt in zip(axes, RUNTIMES):
        for mode, color, marker in zip(MODES, colors, ("o", "s", "^")):
            times = details[rt][mode]["response_s"]
            ax.plot(POINTS, [times[str(n)] for n in POINTS], color=color, marker=marker,
                    linewidth=2, label=LABELS[mode])
        ax.set_title(RUNTIME_NAMES[rt], loc="left", weight="bold")
        ax.set_xticks(POINTS)
        ax.set_xlabel("Calls completed in the same session")
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylim(0, slowest * 1.12)
    axes[0].set_ylabel("Median time to answer (seconds)")
    axes[0].legend(loc="upper left", frameon=False, fontsize=9)
    fig.suptitle("Reusing the execution environment for repeated Python calls", weight="bold", x=.055, ha="left")
    fig.text(.055, .025, f"WSL2 · 100,000 rows per call · {blocks} sessions per condition · Ends at the last answer",
             fontsize=9, color="#4b5563")
    fig.tight_layout(rect=(0, .055, 1, .92))
    fig.savefig(output / "cumulative.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
