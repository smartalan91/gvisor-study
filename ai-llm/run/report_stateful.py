#!/usr/bin/env python3
"""Verify the state recovery experiment and render its two outcome measures."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from report_idle import stats
from stateful_agent import GAP, POLICIES, TTL, expected_rank

ZH = ("保留原容器", "重建，未保存 JSON", "重建，保存 session JSON")
EN = ("Keep container", "Rebuild without state", "Rebuild with state")


def verify(output):
    meta = json.loads((output / "meta.json").read_text())
    done = json.loads((output / "completion.json").read_text())
    records = [json.loads(line) for line in (output / "trials.jsonl").read_text().splitlines()]
    root = Path(__file__).resolve().parents[1]
    for path, expected in meta["source_sha256"].items():
        assert hashlib.sha256((root / path).read_bytes()).hexdigest() == expected, path
    assert meta["gap_s"] == GAP and meta["ttl_s"] == TTL and "--platform=systrap" in meta["runtime"]
    blocks = meta["blocks"]
    assert len(records) == (blocks + 1) * len(POLICIES)
    index = {(r["block"], r["policy"]): r for r in records}
    assert set(index) == {(b, p) for b in range(blocks + 1) for p in POLICIES}
    for policy in POLICIES:
        order = Counter(index[b, policy]["position"] for b in range(1, blocks + 1))
        assert order == {i: blocks // len(POLICIES) for i in range(1, len(POLICIES) + 1)}
    for record in records:
        policy = record["policy"]
        assert GAP <= record["actual_gap_s"] <= GAP + .75
        if policy == "keep":
            assert record["removed_s"] is None
        else:
            assert TTL <= record["removed_s"] < GAP
        assert [sample["portfolio"] for sample in record["sessions"]] == [0, 1]
        assert len({sample["first_id"] for sample in record["sessions"]}) == 2
        assert len({sample["second_id"] for sample in record["sessions"]}) == 2
        assert len({sample["first"]["sha256"] for sample in record["sessions"]}) == 2
        for sample in record["sessions"]:
            first, second = sample["first"], sample["second"]
            assert sample["response_s"] > 0 and first["status"] == "saved" and first["bytes"] > 0
            assert (sample["first_id"] == sample["second_id"]) == (policy == "keep")
            if policy == "lose-state":
                assert second == {"status": "state_missing"}
            else:
                assert second == {"status": "ok", **expected_rank(sample["portfolio"]),
                                  "sha256": first["sha256"]}
            if policy == "save-state":
                assert sample["foreign_session_check"] == {"status": "state_mismatch"}
    total = blocks * len(POLICIES)
    assert done["formal_trials"] == total and done["formal_sessions"] == total * 2 and done["no_residual"]
    demo_path = output / "local_model_demo.json"
    demo = json.loads(demo_path.read_text()) if demo_path.is_file() else None
    if demo and demo["passed"]:
        first, second = demo["steps"]
        assert [first["tool"], second["tool"]] == ["summarize_csv", "rank_regions"]
        assert demo["first_container_removed"] and first["container_id"] != second["container_id"]
        assert second["result"] == {"status": "ok", **expected_rank(0),
                                    "sha256": first["result"]["sha256"]}
    return records, meta, done, demo


def report(output):
    records, meta, done, demo = verify(output)
    data = {}
    for policy in POLICIES:
        samples = [s for r in records if r["block"] and r["policy"] == policy for s in r["sessions"]]
        good = [s for s in samples if s["second"]["status"] == "ok"]
        data[policy] = {
            "completed_sessions": len(good), "trials": len(samples),
            "state_bytes": stats(s["first"]["bytes"] for s in samples),
            "response_ms": stats(s["response_s"] * 1000 for s in samples),
        }
    (output / "metrics.json").write_text(json.dumps(data, indent=2) + "\n")
    lines = [
        "# 回收容器後接續 AI 工具任務", "",
        "第一步分析固定 CSV 並產生 JSON，第二步只讀該份 JSON 並找出營收最高的地區。"
        "每批交錯處理兩個有不同地區篩選條件的 session。主機在第一波完成後等待 8 秒，需回收的組別於第 4 秒開始釋放。",
        "", f"正式 {done['formal_trials']} 批，共 {done['formal_sessions']} 個兩步 session。"
        "每種策略 6 批，執行順序輪換。所有組別用相同 image、systrap、既有資源限制和固定工具。", "",
        "| 策略 | 成功接續 | 第二步回覆時間（中位數，min–max） |",
        "|---|---:|---:|",
    ]
    for policy, label in zip(POLICIES, ZH):
        item = data[policy]
        m = item["response_ms"]
        extra = "，回覆缺少中間結果" if policy == "lose-state" else ""
        lines.append(f"| {label} | {item['completed_sessions']}/{item['trials']} | "
                     f"{m['median']:.1f} ms（{m['min']:.1f}–{m['max']:.1f}）{extra} |")
    saved = data["save-state"]["state_bytes"]
    lines += [
        "", f"持久化組每個 session 的 JSON 為 {saved['min']}–{saved['max']} bytes。重建後重新讀取的 SHA-256 與第一步相同，"
        "每次也檢查帶另一個 session 識別的請求會得到 state_mismatch。第二步時間包含必要的新容器建立和 docker exec。", "",
        "![任務接續正確性與回覆時間](stateful_agent.png)", "",
        "## 真實模型的工具呼叫", "",
    ]
    if demo and demo["passed"]:
        first, second = demo["steps"]
        lines += [
            f"**本機 Qwen demo 通過。** 模型先輸出 `{first['tool']}`。第一個容器退出後，模型根據「報告已保存」選出"
            f" `{second['tool']}`，再由新容器讀回 JSON，得到地區 {second['result']['region']}、"
            f"營收 {second['result']['revenue_cents']} cents。",
            "模型在 sandbox 外，控制程式驗證工具名稱後才執行固定工具。模型時間另記，未納入上述比較。"
            "這是一個工具路由與任務接續 demo，模型輸出受兩個已定義工具的文法限制。",
            "", "[本機模型原始輸出與工具紀錄](local_model_demo.json)", "",
        ]
    else:
        lines += ["模型 demo 未完成。正式對照使用固定工具。", ""]
    lines += [
        "本輪保存的是明確的業務中間結果。重建組重新啟動程序，沒有恢復程序記憶體、連線或系統狀態。"
        "不同 session 識別的案例測的是應用程式檢查，不是對任意程式或底層隔離的安全證明。"
        "JSON 放在主機暫存工作區，實驗終了清除。斷電持久性、分散式存放、模型效果及長時間流量未評估。",
        "", "[逐批結果](trials.jsonl) · [環境與來源](meta.json) · [統計值](metrics.json) · [完成紀錄](completion.json)",
    ]
    (output / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    plot(output, data)
    print(f"Verified {done['formal_sessions']} sessions; local model demo passed: {bool(demo and demo['passed'])}")


def plot(output, data):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (left, right) = plt.subplots(1, 2, figsize=(10.2, 4.1), sharey=True)
    colors = ("#007f86", "#778499", "#b35412")
    for i, (policy, color) in enumerate(zip(POLICIES, colors)):
        row = data[policy]
        n, total = row["completed_sessions"], row["trials"]
        left.barh(i, n / total * 100, color=color)
        left.text(n / total * 100 + 2, i, f"{n}/{total}", va="center", fontsize=10)
        value = row["response_ms"]
        right.barh(i, value["median"], color=color,
                   xerr=[[value["median"] - value["min"]], [value["max"] - value["median"]]],
                   capsize=3)
        if not n:
            right.text(value["max"] + 25, i, "State missing", va="center", fontsize=9)
    left.set_xlim(0, 117)
    right.set_xlim(0, max(row["response_ms"]["max"] for row in data.values()) * 1.20)
    left.set_yticks(range(len(EN)), EN)
    left.invert_yaxis()
    left.set_title("Completed both steps", loc="left", weight="bold")
    right.set_title("Time to second reply", loc="left", weight="bold")
    left.set_xlabel("Sessions completed (%)")
    right.set_xlabel("Milliseconds (median; min/max)")
    for ax in (left, right):
        ax.grid(axis="x", alpha=.25)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("Can a tool session continue after its sandbox is released?", weight="bold", x=.05, ha="left")
    fig.text(.05, .025, "gVisor systrap on WSL2 · 8 s idle gap · 12 sessions per condition", color="#4b5563")
    fig.tight_layout(rect=(0, .06, 1, .90))
    fig.savefig(output / "stateful_agent.png", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    report(parser.parse_args().output)
