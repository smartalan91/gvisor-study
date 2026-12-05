#!/usr/bin/env python3
"""Verify the idle experiment and plot the memory–response tradeoff."""
import argparse
import hashlib
import json
import statistics
from collections import Counter
from pathlib import Path

from idle_tradeoff import GAP, SNAPSHOTS
from session_reuse import EXPECTED, MODES, RUNTIMES

NAMES = {"runc": "runc", "runsc": "gVisor systrap"}
LABELS = ("Release container", "Keep container", "Keep container and Python")
ZH = ("關閉容器", "只保留容器", "保留容器與 Python")


def stats(values):
    samples = list(values)
    return {"median": statistics.median(samples), "min": min(samples), "max": max(samples)}


def validate(output):
    meta = json.loads((output / "meta.json").read_text())
    done = json.loads((output / "completion.json").read_text())
    rows = [json.loads(line) for line in (output / "trials.jsonl").read_text().splitlines()]
    root = Path(__file__).resolve().parents[2]
    for path, expected in meta["source_sha256"].items():
        assert hashlib.sha256((root / path).read_bytes()).hexdigest() == expected, path
    conditions = {(rt, mode) for rt in RUNTIMES for mode in MODES}
    blocks = meta["blocks"]
    assert meta["gap_s"] == GAP and tuple(meta["snapshot_targets_s"]) == SNAPSHOTS
    assert len(rows) == (blocks + 1) * len(conditions)
    assert done["formal_trials"] == blocks * len(conditions)
    assert done["formal_answers"] == 2 * done["formal_trials"]
    assert done["formal_snapshots"] == len(SNAPSHOTS) * done["formal_trials"]
    assert done["no_residual"]
    indexed = {}
    for row in rows:
        block, rt, mode = row["block"], row["runtime"], row["mode"]
        key = block, rt, mode
        assert key not in indexed and 0 <= block <= blocks and (rt, mode) in conditions
        indexed[key] = row
        assert GAP <= row["idle_before_request_s"] <= GAP + 0.5
        assert row["next_response_s"] > 0
        assert len(row["calls"]) == 2 and len(row["snapshots"]) == len(SNAPSHOTS)
        for request, result in enumerate(row["calls"], 1):
            assert result["request"] == request and result["correct"] and result["csv_answer"] == EXPECTED
        for target, sample in zip(SNAPSHOTS, row["snapshots"]):
            assert target <= sample["idle_s"] <= target + 0.5
            assert sample["idle_s"] <= sample["sample_end_s"] < GAP
            assert sample["pss_kib"] == sum(proc["pss_kib"] for proc in sample["processes"])
            assert bool(sample["processes"]) == (mode != MODES[0])
            if sample["processes"]:
                pids = {proc["pid"] for proc in sample["processes"]}
                assert len(pids) == len(sample["processes"])
                assert all(proc["pss_kib"] > 0 for proc in sample["processes"])
                assert sum(proc["comm"].startswith("containerd-shim") for proc in sample["processes"]) == 1
    for rt, mode in conditions:
        positions = Counter(indexed[b, rt, mode]["position"] for b in range(1, blocks + 1))
        assert positions == {i: blocks // len(conditions) for i in range(1, len(conditions) + 1)}
    return indexed, meta, done


def report(output):
    indexed, meta, done = validate(output)
    blocks = range(1, meta["blocks"] + 1)
    measurements = {}
    paired = {}
    for rt in RUNTIMES:
        measurements[rt] = {}
        for mode in MODES:
            trials = [indexed[b, rt, mode] for b in blocks]
            measurements[rt][mode] = {
                "pss_1s_mib": stats(t["snapshots"][0]["pss_kib"] / 1024 for t in trials),
                "pss_4s_mib": stats(t["snapshots"][1]["pss_kib"] / 1024 for t in trials),
                "next_response_ms": stats(t["next_response_s"] * 1000 for t in trials),
                "next_import_ms": stats(t["calls"][1]["phases"]["import_s"] * 1000 for t in trials),
            }
        paired[rt] = {}
        for old, new in zip(MODES, MODES[1:]):
            pairs = [(indexed[b, rt, old], indexed[b, rt, new]) for b in blocks]
            paired[rt][new] = {
                "pss_extra_mib": stats((b["snapshots"][1]["pss_kib"] - a["snapshots"][1]["pss_kib"])
                                       / 1024 for a, b in pairs),
                "response_saved_ms": stats((a["next_response_s"] - b["next_response_s"]) * 1000
                                           for a, b in pairs),
            }
    (output / "metrics.json").write_text(
        json.dumps({"measurements": measurements, "paired": paired}, indent=2) + "\n")
    lines = [
        "# AI 工具呼叫有空檔時的記憶體與回覆速度", "",
        f"正式量測 {done['formal_trials']} 組，每組呼叫兩次相同工具，兩次之間等待 5 秒。"
        f"{done['formal_answers']} 次 CSV 摘要均符合預期，共保存 {done['formal_snapshots']} 筆空檔記憶體快照。",
        "", "每個 runtime 比較三種做法。A 完成第一個任務後關閉容器，下一次請求抵達才重建；B 保留容器，每次新開子 Python；C 同時保留容器與 Python。"
        "沿用首輪 image ID、100,000 筆合成資料與容器限制，每個條件 6 組，順序在各輪平衡。全部在同一台 WSL2 筆電執行。", "",
        "## 實測", "",
        "| Runtime | 空檔策略 | 1 秒 PSS | 4 秒 PSS | 下一次回覆時間（min–max） |",
        "|---|---|---:|---:|---:|",
    ]
    for rt in RUNTIMES:
        for mode, label in zip(MODES, ZH):
            m = measurements[rt][mode]
            latency = m["next_response_ms"]
            lines.append(f"| {NAMES[rt]} | {label} | {m['pss_1s_mib']['median']:.1f} MiB "
                         f"| {m['pss_4s_mib']['median']:.1f} MiB | {latency['median']:.1f} ms "
                         f"（{latency['min']:.1f}–{latency['max']:.1f}） |")
    lines += [
        "", "皆為中位數。下一次回覆計時從 5 秒空檔結束、第二次請求抵達開始，直到答案收到為止。"
        "A 的回覆時間包含重新啟動容器，所有組別都包含重新讀 CSV、計算和答案驗證。", "",
        "| Runtime | 策略改變 | 4 秒時多用 PSS | 下一次省下時間 |",
        "|---|---|---:|---:|",
    ]
    for rt in RUNTIMES:
        for new, label in zip(MODES[1:], ("A → B", "B → C")):
            change = paired[rt][new]
            pss, latency = change["pss_extra_mib"], change["response_saved_ms"]
            lines.append(f"| {NAMES[rt]} | {label} | {pss['median']:.1f} MiB "
                         f"（{pss['min']:.1f}–{pss['max']:.1f}） | {latency['median']:.1f} ms "
                         f"（{latency['min']:.1f}–{latency['max']:.1f}） |")
    lines += [
        "", "同一輪先算差值，再取中位數與最小–最大值。",
        "", "![閒置記憶體與下一次回覆時間](idle_tradeoff.png)", "",
        "PSS 來自 WSL2 Ubuntu 端每個容器的 containerd shim 與其後代在 /proc 的 smaps_rollup。共享記憶體依比例計入。"
        "A 組每次取樣都確認該容器和 shim 已消失，因此 0 代表這個程序樹不存在。整台主機的 cache、Docker 共用程序與核心記憶體均未納入。"
        "取樣只捕捉 1 秒與 4 秒兩個時間點，測試採串行，沒有同時開多個 session 或施加記憶體壓力，無法直接換算可部署的 session 數量。",
        "", "第二輪量連續呼叫的總時間，這輪量短暫空檔內的記憶體與空檔後的回覆延遲。資料適用於單一 session 與固定 CPU Python 任務。"
        "跨 session 隔離、保留期限、模型等待時間及 checkpoint/restore 是不同問題。",
        "", "原始資料見 [trials.jsonl](trials.jsonl)、[meta.json](meta.json)、[completion.json](completion.json) 與 [metrics.json](metrics.json)。",
    ]
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plot(output, measurements, meta["blocks"])
    print(f"Verified {done['formal_answers']} answers and {done['formal_snapshots']} PSS snapshots")


def plot(output, measurements, blocks):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10.6, 4.5), sharex=True, sharey=True)
    handles = []
    for index, (axis, rt) in enumerate(zip(axes, RUNTIMES)):
        for mode, label, color, marker in zip(MODES, LABELS, ("#53647a", "#007f86", "#b35412"), ("o", "s", "^")):
            row = measurements[rt][mode]
            x, y = row["pss_4s_mib"], row["next_response_ms"]
            point = axis.errorbar(x["median"], y["median"],
                                  xerr=[[x["median"] - x["min"]], [x["max"] - x["median"]]],
                                  yerr=[[y["median"] - y["min"]], [y["max"] - y["median"]]],
                                  color=color, marker=marker, markersize=8, capsize=4, label=label)
            if index == 0:
                handles.append(point)
        axis.set_title(NAMES[rt], loc="left", weight="bold")
        axis.set_xlabel("Idle process PSS at 4 s (MiB)")
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(alpha=0.24)
    max_x = max(m["pss_4s_mib"]["max"] for rt in measurements.values() for m in rt.values())
    max_y = max(m["next_response_ms"]["max"] for rt in measurements.values() for m in rt.values())
    axes[0].set_xlim(-max_x * .05, max_x * 1.12)
    axes[0].set_ylim(-max_y * .035, max_y * 1.1)
    axes[0].set_ylabel("Next tool response (ms)")
    fig.suptitle("Memory and response time after a 5-second idle gap", x=.06, ha="left", weight="bold")
    fig.legend(handles=handles, labels=LABELS, loc="upper center", bbox_to_anchor=(.5, .905),
               ncol=3, frameon=False, fontsize=10)
    fig.text(.06, .025, f"WSL2 · {blocks} sessions per condition · Points = medians · Bars = min/max", color="#4b5563")
    fig.tight_layout(rect=(0, .07, 1, .83))
    fig.savefig(output / "idle_tradeoff.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
