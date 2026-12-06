#!/usr/bin/env python3
"""Verify timeout-policy timing and produce slides and results from raw batches."""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from idle_timeout_policy import CONDITIONS, GAPS, POLICIES, RUNTIME, SAMPLES, SESSIONS, TTL
from report_idle import stats
from session_reuse import EXPECTED

ZH = ("持續保留", "閒置 4 秒後釋放", "立即釋放")
EN = ("Keep through idle", "Release after 4 s", "Release immediately")


def verify(output):
    meta = json.loads((output / "meta.json").read_text())
    done = json.loads((output / "completion.json").read_text())
    rows = [json.loads(line) for line in (output / "batches.jsonl").read_text().splitlines()]
    root = Path(__file__).resolve().parents[2]
    for path, expected in meta["source_sha256"].items():
        assert hashlib.sha256((root / path).read_bytes()).hexdigest() == expected, path
    blocks = meta["blocks"]
    assert meta["runtime"] == RUNTIME and "--platform=systrap" in meta["runtime_args"]
    assert tuple(meta["gaps_s"]) == GAPS and meta["ttl_s"] == TTL and meta["sessions"] == SESSIONS
    assert len(rows) == (blocks + 1) * len(CONDITIONS)
    index = {(row["block"], row["gap_s"], row["policy"]): row for row in rows}
    assert set(index) == {(b, gap, policy) for b in range(blocks + 1) for gap, policy in CONDITIONS}
    for gap, policy in CONDITIONS:
        positions = Counter(index[b, gap, policy]["position"] for b in range(1, blocks + 1))
        assert positions == {i: blocks // len(CONDITIONS) for i in range(1, len(CONDITIONS) + 1)}
    for (_, gap, policy), row in index.items():
        assert gap <= row["actual_gap_s"] <= gap + .6
        trigger = {"keep": None, "timeout": TTL if gap > TTL else None, "release": 0}[policy]
        release = row["release"]
        assert (release is None) == (trigger is None)
        if release:
            assert trigger <= release["trigger_s"] <= trigger + .6
            assert release["trigger_s"] <= release["removed_s"] < row["actual_gap_s"]
        assert tuple(s["target_s"] for s in row["samples"]) == SAMPLES[gap]
        for sample in row["samples"]:
            assert sample["target_s"] <= sample["start_s"] <= sample["target_s"] + .6
            assert sample["start_s"] <= sample["end_s"] < gap
            trees = sample["trees"]
            should_exist = trigger is None or sample["target_s"] < trigger
            assert len(trees) == (SESSIONS if should_exist else 0)
            if not should_exist:
                assert release["removed_s"] <= sample["start_s"]
            pids = [p["pid"] for tree in trees for p in tree]
            assert len(pids) == len(set(pids))
            assert all(sum(p["comm"].startswith("containerd-shim") for p in tree) == 1
                       for tree in trees)
            assert all(p["pss_kib"] > 0 for tree in trees for p in tree)
            assert sample["pss_kib"] == sum(p["pss_kib"] for tree in trees for p in tree)
        for request, key in ((1, "first"), (2, "second")):
            assert len(row[key]) == SESSIONS
            for reply in row[key]:
                assert 0 <= reply["start_offset_s"] < reply["response_s"]
                answer = reply["answer"]
                assert answer["request"] == request and answer["correct"] and answer["csv_answer"] == EXPECTED
        assert row["next_launch_and_dispatch_s"] >= 0
        assert math.isclose(row["batch_reply_s"],
                            row["next_launch_and_dispatch_s"] + max(r["response_s"] for r in row["second"]),
                            rel_tol=0, abs_tol=1e-12)
    assert done["no_residual"] and done["formal_batches"] == blocks * len(CONDITIONS)
    assert done["formal_answers"] == 2 * SESSIONS * done["formal_batches"]
    return index, meta, done


def report(output):
    index, meta, done = verify(output)
    blocks = range(1, meta["blocks"] + 1)
    data = {}
    for gap in GAPS:
        data[gap] = {}
        for policy in POLICIES:
            rows = [index[b, gap, policy] for b in blocks]
            data[gap][policy] = {
                "batch_reply_ms": stats(r["batch_reply_s"] * 1000 for r in rows),
                "pss_mib": {target: stats(r["samples"][i]["pss_kib"] / 1024 for r in rows)
                            for i, target in enumerate(SAMPLES[gap])},
                "warm_batches": sum(r["release"] is None for r in rows),
            }
    paired = {}
    for gap in GAPS:
        paired[gap] = {}
        for baseline in ("keep", "release"):
            paired[gap][baseline] = stats(
                (index[b, gap, "timeout"]["batch_reply_s"] - index[b, gap, baseline]["batch_reply_s"]) * 1000
                for b in blocks)
    (output / "metrics.json").write_text(
        json.dumps({"conditions": data, "timeout_minus_baseline_ms": paired}, indent=2) + "\n")
    lines = [
        "# AI 工具 session 的閒置回收期限", "",
        "四個獨立的 gVisor systrap session 都先完成一波相同的 100,000 筆 CSV 分析，然後空等 2 或 8 秒。"
        "比較整個空檔都保留、閒置 4 秒關容器、第一波完成就關容器三種策略。"
        "每條件 6 批，順序輪換平衡，所有容器使用同一 image。", "",
        f"正式 {done['formal_batches']} 批、兩波共 {done['formal_answers']} 次答案均正確。", "",
        "| 空檔 | 策略 | 1.25 秒的 PSS | 6.25 秒的 PSS | 第二波整批完成時間（min–max） |",
        "|---:|---|---:|---:|---:|",
    ]
    for gap in GAPS:
        for policy, name in zip(POLICIES, ZH):
            entry = data[gap][policy]
            latency = entry["batch_reply_ms"]
            early = f"{entry['pss_mib'][1.25]['median']:.1f} MiB"
            late = f"{entry['pss_mib'][6.25]['median']:.1f} MiB" if gap == 8 else "—"
            lines.append(f"| {gap} 秒 | {name} | {early} | {late} | {latency['median']:.1f} ms "
                         f"（{latency['min']:.1f}–{latency['max']:.1f}） |")
    lines += [
        "", "表中各值為六批中位數。第二波計時自請求抵達到最後一個回答；被回收的組別從請求抵達才新建容器與 Python，包含重建成本。"
        "2 秒空檔結束早於 6.25 秒，因此只有一次 PSS 取樣。", "",
        f"4 秒回收組在 2 秒空檔保留了 {data[2]['timeout']['warm_batches']}/{meta['blocks']} 批，"
        f"在 8 秒空檔保留了 {data[8]['timeout']['warm_batches']}/{meta['blocks']} 批。"
        "同輪配對的延遲差另存於 metrics.json，避免將兩個中位數直接相減當成配對結果。", "",
        "![閒置策略的延遲與記憶體](idle_timeout_policy.png)", "",
        "記憶體採 WSL2 Ubuntu 上各容器的 shim 與後代程序合計 PSS。0 MiB 代表驗證過舊程序樹已退出。"
        "PSS 未納入共用 Docker、主機核心與未映射快取，兩次快照也不等於整段空檔的平均 RAM。", "",
        "這是兩種固定空檔各六批的受控比較。4 秒是刻意介於兩種空檔的測試設定，最佳期限會受實際請求間隔與資源壓力影響。"
        "本輪使用同一台 WSL2 上的固定工具，沒有模型等待、跨 session 狀態保存或持續流量。", "",
        "[逐批資料](batches.jsonl) · [環境與來源](meta.json) · [統計數值](metrics.json) · [完成紀錄](completion.json)",
    ]
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plot(output, data)
    print(f"Verified {done['formal_batches']} batches and {done['formal_answers']} correct answers")


def plot(output, data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.4))
    colors = ("#007f86", "#b35412", "#53647a")
    for axis, title, ylabel, ticks, values in (
        (axes[0], "Second burst", "Time to last reply (ms)", ("2 s gap", "8 s gap"),
         lambda policy: [data[g][policy]["batch_reply_ms"] for g in GAPS]),
        (axes[1], "Memory during the 8 s gap", "Total process PSS (MiB)", ("At 1.25 s", "At 6.25 s"),
         lambda policy: [data[8][policy]["pss_mib"][target] for target in SAMPLES[8]]),
    ):
        for i, (policy, color, label) in enumerate(zip(POLICIES, colors, EN)):
            points = values(policy)
            med = [v["median"] for v in points]
            err = [[v["median"] - v["min"] for v in points], [v["max"] - v["median"] for v in points]]
            axis.bar([j + (i - 1) * .23 for j in range(len(ticks))], med, width=.21,
                     yerr=err, capsize=3, color=color, label=label)
        axis.set_title(title, loc="left", weight="bold")
        axis.set_ylabel(ylabel)
        axis.set_xticks(range(len(ticks)), ticks)
        axis.grid(axis="y", alpha=.24)
        axis.set_axisbelow(True)
        axis.spines[["right", "top"]].set_visible(False)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(.5, .90),
               ncol=3, frameon=False)
    fig.suptitle("When should an AI tool session release its sandbox?", x=.05, ha="left", weight="bold")
    fig.text(.05, .025, "gVisor systrap on WSL2 · 4 sessions per batch · Bars show medians and min/max",
             fontsize=9, color="#4b5563")
    fig.tight_layout(rect=(0, .06, 1, .80))
    fig.savefig(output / "idle_timeout_policy.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
