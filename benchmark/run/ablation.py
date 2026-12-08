#!/usr/bin/env python3
"""Summarise a run that compares gVisor's default set-up with one feature switched off at a time.

    python ablation.py ../results/<name>

Reads <dir>/records.jsonl, written by bench.py with
--runtimes runc,runsc,runsc-nopatch,runsc-nodirectfs,runsc-nooverlay,runsc-hostnet
(setup/04_ablation_runtimes.sh registers the extra runtimes), and writes
<dir>/summary.md and <dir>/figures/ablation.png. Needs matplotlib.
"""
import argparse
import statistics
from pathlib import Path

import plot

DEFAULT = ("runsc", "gVisor 預設", plot.RUNTIMES[1][2])
SWITCHES = [  # runtime, column heading; no colour of their own: they are not runtimes to tell apart
    ("runsc-nopatch", "關 patching", None),
    ("runsc-nodirectfs", "關 directfs", None),
    ("runsc-nooverlay", "關 overlay", None),
    ("runsc-hostnet", "關 netstack", None),
]
FULL_NAMES = {
    "runsc-nopatch": "關 syscall patching（`--systrap-disable-syscall-patching`）",
    "runsc-nodirectfs": "關 directfs（`--directfs=false`）",
    "runsc-nooverlay": "關 rootfs overlay（`--overlay2=none`）",
    "runsc-hostnet": "關 netstack，改用 host 的網路堆疊（`--network=host`）",
}

ROWS = [  # group heading, metrics
    ("System call 與記憶體配置", ["syscall_getppid", "syscall_getppid_indirect", "mmap_map", "mmap_touch_page"]),
    ("檔案：bind mount", ["files_openclose_bind", "files_createunlink_bind", "fio_randread", "fio_seqread"]),
    ("檔案：image rootfs 與 tmpfs", ["files_openclose_rootfs", "files_createunlink_rootfs",
                                     "files_openclose_tmpfs"]),
    ("網路", ["iperf_into_container", "iperf_out_of_container", "http_keepalive_rps",
              "http_keepalive_p99", "http_newconn_rps"]),
    ("啟動與記憶體", ["startup", "mem_idle_total"]),
]
WORDS = {
    "title": "把 gVisor 的功能一次關掉一個：相對於預設值的成本倍數",
    "subtitle": "大於 1 表示關掉後變慢或占用更多，也就是這個功能省下的成本；小於 1 表示關掉後反而變好。各次量測的中位數。",
    "base": "gVisor 預設的量測值",
    "scale": ("關掉後變好", "1×（沒有差別）", "關掉後變差"),
}


def clearly_different(a, b):
    """The two sets of samples do not overlap, and their medians are at least 10% apart."""
    ma, mb = statistics.median(a), statistics.median(b)
    apart = max(ma, mb) / min(ma, mb) >= 1.1 if min(ma, mb) > 0 else True
    return apart and (min(a) > max(b) or min(b) > max(a))


def write_table(path, values, units, title):
    lines = [f"# {title}", "",
             "各次量測的中位數。「gVisor 預設」的括號是相對於 runc 的倍數；"
             "後面四欄的括號是相對於 gVisor 預設的倍數（同一個單位直接相除，不分方向）。"
             "粗體表示和預設值有明確差別：兩組量測值的範圍不重疊，而且中位數相差 10% 以上。", ""]
    lines += [f"- {heading}：{FULL_NAMES[key]}" for key, heading, _ in SWITCHES]
    lines += ["", "| 指標 | 方向 | 次數 | runc | gVisor 預設 | " + " | ".join(h for _, h, _ in SWITCHES) + " |",
              "|---|---|---|---|---|" + "---|" * len(SWITCHES)]
    for metric, (label, better) in plot.METRICS.items():
        per_runtime = values.get(metric, {})
        if not per_runtime.get(DEFAULT[0]):
            continue
        default = statistics.median(per_runtime[DEFAULT[0]])
        cells = []
        if per_runtime.get("runc"):
            native = statistics.median(per_runtime["runc"])
            cells += [plot.fmt(native, units[metric]),
                      f"{plot.fmt(default, units[metric])} ({plot.times(default / native)})"]
        else:
            cells += ["—", plot.fmt(default, units[metric])]
        for key, _, _ in SWITCHES:
            samples = per_runtime.get(key)
            if not samples:
                cells.append("—")
                continue
            median = statistics.median(samples)
            cell = f"{plot.fmt(median, units[metric])} ({plot.times(median / default)})"
            cells.append(f"**{cell}**" if clearly_different(samples, per_runtime[DEFAULT[0]]) else cell)
        count = max(len(v) for v in per_runtime.values())
        lines.append(f"| {label} | {better} | {count} | " + " | ".join(cells) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path, help="directory holding records.jsonl")
    args = parser.parse_args()

    plot.use_chinese_font()
    values, units = plot.load(args.results)
    figures = args.results / "figures"
    figures.mkdir(exist_ok=True)
    plot.overview_figure(figures / "ablation.png", values, units, ROWS, base=DEFAULT, columns=SWITCHES,
                         words=WORDS)
    write_table(args.results / "summary.md", values, units, f"設定對照：{args.results.name}")
    print(f"wrote {figures / 'ablation.png'} and {args.results / 'summary.md'}")


if __name__ == "__main__":
    main()
