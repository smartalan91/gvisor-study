#!/usr/bin/env python3
"""Audit burst results and summarize aggregate idle PSS and response latency."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median

from concurrent_sessions import CONDITIONS, GAP, POLICIES, PSS_AT, RUNTIME, SIZES
from report_idle import stats
from session_reuse import EXPECTED

LABELS = ("只保留容器", "保留容器與 Python")


def verify(output):
    meta = json.loads((output / "meta.json").read_text())
    done = json.loads((output / "completion.json").read_text())
    rows = [json.loads(line) for line in (output / "batches.jsonl").read_text().splitlines()]
    root = Path(__file__).resolve().parents[2]
    for file, expected in meta["source_sha256"].items():
        assert hashlib.sha256((root / file).read_bytes()).hexdigest() == expected, file
    assert meta["runtime"] == RUNTIME and "--platform=systrap" in meta["runtime_args"]
    assert meta["gap_s"] == GAP and meta["pss_at_s"] == PSS_AT
    blocks = meta["blocks"]
    assert len(rows) == (blocks + 1) * len(CONDITIONS)
    for block in range(blocks + 1):
        groups = [r for r in rows if r["block"] == block]
        assert [(r["position"]) for r in groups] == list(range(1, len(CONDITIONS) + 1))
        assert {(r["sessions"], r["policy"]) for r in groups} == set(CONDITIONS)
    index = {(r["block"], r["sessions"], r["policy"]): r for r in rows}
    all_ids = set()
    for (block, size, policy), row in index.items():
        assert len(row["container_ids"]) == size and len(set(row["container_ids"])) == size
        assert all_ids.isdisjoint(row["container_ids"])
        all_ids.update(row["container_ids"])
        assert GAP <= row["actual_gap_s"] <= GAP + 0.5
        assert PSS_AT <= row["pss_sample_start_s"] <= PSS_AT + 0.5
        assert row["pss_sample_start_s"] <= row["pss_sample_end_s"] < GAP
        assert len(row["pss_trees"]) == size
        all_procs = [p for tree in row["pss_trees"] for p in tree]
        assert len({p["pid"] for p in all_procs}) == len(all_procs)
        assert all(sum(proc["comm"].startswith("containerd-shim") for proc in tree) == 1
                   for tree in row["pss_trees"])
        assert all(proc["pss_kib"] > 0 for proc in all_procs)
        assert row["total_pss_kib"] == sum(p["pss_kib"] for p in all_procs)
        for request, field in [(1, "first"), (2, "second")]:
            assert len(row[field]) == size
            for reply in row[field]:
                assert 0 <= reply["start_offset_s"] < reply["response_s"]
                answer = reply["answer"]
                assert answer["request"] == request and answer["correct"] and answer["csv_answer"] == EXPECTED
                assert answer["versions"] == {"numpy": "2.2.6", "pandas": "2.2.3"}
    for size, policy in CONDITIONS:
        positions = Counter(index[b, size, policy]["position"] for b in range(1, blocks + 1))
        assert positions == {i: blocks // len(CONDITIONS) for i in range(1, len(CONDITIONS) + 1)}
    next_count = blocks * sum(size for size, _ in CONDITIONS)
    assert done["no_residual"] and done["formal_bursts"] == blocks * len(CONDITIONS)
    assert done["formal_correct_next_requests"] == done["formal_next_requests"] == next_count
    return index, meta, done


def typical(row):
    return median(reply["response_s"] for reply in row["second"]) * 1000


def last(row):
    return max(reply["response_s"] for reply in row["second"]) * 1000


def pss(row):
    return row["total_pss_kib"] / 1024


def report(output):
    index, meta, done = verify(output)
    blocks = range(1, meta["blocks"] + 1)
    measurements = {}
    comparisons = {}
    for size in SIZES:
        measurements[size] = {}
        pairs = [[index[b, size, policy] for policy in POLICIES] for b in blocks]
        for policy, trials in zip(POLICIES, zip(*pairs)):
            measurements[size][policy] = {
                "aggregate_pss_mib": stats(map(pss, trials)),
                "typical_reply_ms": stats(map(typical, trials)),
                "last_reply_ms": stats(map(last, trials)),
                "maximum_dispatch_skew_ms": max(
                    (max(r["start_offset_s"] for r in t["second"]) -
                     min(r["start_offset_s"] for r in t["second"])) * 1000 for t in trials),
                "correct_second_replies": size * meta["blocks"],
            }
        comparisons[size] = {
            "extra_pss_mib": stats(pss(keep) - pss(child) for child, keep in pairs),
            "typical_reply_saved_ms": stats(typical(child) - typical(keep) for child, keep in pairs),
            "last_reply_saved_ms": stats(last(child) - last(keep) for child, keep in pairs),
        }
    (output / "metrics.json").write_text(json.dumps(
        {"measurements": measurements, "paired": comparisons}, indent=2) + "\n")
    skew = max(row["maximum_dispatch_skew_ms"] for size in measurements.values() for row in size.values())
    lines = [
        "# 多個 AI 工具 session 的併發重用實驗", "",
        f"在 gVisor systrap 比較 1、4、8 個獨立容器同時接收請求。正式量 {done['formal_bursts']} 個批次，"
        f"{done['formal_next_requests']} 次第二波工具請求均完成並通過答案檢查。第一波同樣核對 {done['formal_next_requests']} 次。", "",
        f"使用同一台 WSL2 筆電、同一 image ID 與 100,000 筆合成銷售資料，Ubuntu 可見 {meta['linux_cpus']} 個邏輯 CPU。"
        "每個容器限制 2 CPU、2 GiB、64 PID，BLAS 單執行緒，網路關閉。每條件 6 批，位置輪換平衡，另外每組試跑一批。", "",
        "第一波請求完成後，從最後一個答案開始等 5 秒。在第 3 秒開始取樣各個容器的 shim 與其後代 PSS，"
        "並確認一個主機程序只計入一次。第二波以同一個放行時間開始計時，包含程式接收請求與排程等待。"
        f"本輪第二波各批次發送時間差最大為 {skew:.2f} ms。", "",
        "| 同時使用的 session | 空檔策略 | PSS 合計 | 一般回覆 | 整批完成（min–max） | 正確／送出 |",
        "|---:|---|---:|---:|---:|---:|",
    ]
    for size in SIZES:
        for policy, label in zip(POLICIES, LABELS):
            m = measurements[size][policy]
            tail = m["last_reply_ms"]
            count = m["correct_second_replies"]
            lines.append(f"| {size} | {label} | {m['aggregate_pss_mib']['median']:.1f} MiB | "
                         f"{m['typical_reply_ms']['median']:.1f} ms | {tail['median']:.1f} ms "
                         f"（{tail['min']:.1f}–{tail['max']:.1f}） | {count}/{count} |")
    lines += [
        "", "「一般回覆」是每批先取回覆時間中位數，再取六批的中位數。「整批完成」是每批取最後一個回覆時間，再取六批的中位數。各批從同一個放行時間算起。", "",
        "| 同時使用的 session | 長駐 Python 額外 PSS | 整批少等多久 |",
        "|---:|---:|---:|",
    ]
    for size in SIZES:
        extra, gain = (comparisons[size][key] for key in ("extra_pss_mib", "last_reply_saved_ms"))
        lines.append(f"| {size} | {extra['median']:.1f} MiB（{extra['min']:.1f}–{extra['max']:.1f}） | "
                     f"{gain['median']:.1f} ms（{gain['min']:.1f}–{gain['max']:.1f}） |")
    lines += [
        "", "上表每輪先算兩種策略的差，再取中位數與最小–最大值。", "",
        "![不同併發數的記憶體與回覆延遲](concurrent_sessions.png)", "",
        "PSS 是容器相關程序的比例分攤常駐記憶體，涵蓋共享映射的比例分配，未計共用 Docker、主機核心與未映射快取。"
        "本輪量的是一波同時到達的固定請求。持續流量、更多 session、其他 runtime、模型回應及記憶體壓力需要獨立量測。", "",
        "[逐批原始資料](batches.jsonl) · [環境與來源 hash](meta.json) · [數值與配對差](metrics.json) · [完成紀錄](completion.json)",
    ]
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plot(output, measurements, meta["blocks"])
    print(f"Verified {done['formal_bursts']} batches and {2 * done['formal_next_requests']} answers")


def plot(output, measurements, blocks):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.4))
    for ax, key, label in zip(axes, ("aggregate_pss_mib", "last_reply_ms"),
                                ("Total idle process PSS (MiB)", "Time until last reply (ms)")):
        for policy, color, marker, legend in zip(POLICIES, ("#007f86", "#b35412"), ("s", "^"),
                                                  ("Keep container", "Keep container and Python")):
            vals = [measurements[size][policy][key] for size in SIZES]
            mid = [v["median"] for v in vals]
            errors = [[v["median"] - v["min"] for v in vals], [v["max"] - v["median"] for v in vals]]
            ax.errorbar(SIZES, mid, yerr=errors, color=color, marker=marker, capsize=4, label=legend)
        ax.set_xticks(SIZES)
        ax.set_xlabel("Concurrent sessions")
        ax.set_ylabel(label)
        ax.set_ylim(bottom=0)
        ax.grid(axis="y", alpha=.24)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].legend(loc="upper left", frameon=False, fontsize=9)
    fig.suptitle("Keeping Python resident across concurrent gVisor sessions", x=.06, ha="left", weight="bold")
    fig.text(.06, .025, f"gVisor systrap on WSL2 · 5 s idle gap · {blocks} batches per condition · Bars = min/max",
             fontsize=9, color="#4b5563")
    fig.tight_layout(rect=(0, .06, 1, .92))
    fig.savefig(output / "concurrent_sessions.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
