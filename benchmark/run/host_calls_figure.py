#!/usr/bin/env python3
"""Draw one picture from a host system call run: what the host kernel saw of getppid.

    python host_calls_figure.py ../results/<name>

Reads <dir>/host_syscalls.json, written by host_syscalls.py, and writes
<dir>/figures/getppid.png (1920x1080, for the demo video). Needs matplotlib.
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

import plot

WIDTH, HEIGHT = 9.6, 5.4  # inches; 1920x1080 at plot.DPI
COLUMNS = [  # x of the right edge, heading
    (4.2, "程式呼叫 getppid 的次數"),
    (6.3, "host 收到的 getppid"),
    (9.0, "host 收到的所有 system call"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path, help="directory holding host_syscalls.json")
    args = parser.parse_args()
    runs = json.loads((args.results / "host_syscalls.json").read_text(encoding="utf-8"))["runs"]
    by_runtime = {run["runtime"]: run for run in runs if run["workload"] == "syscall"}

    plot.use_chinese_font()
    fig = plt.figure(figsize=(WIDTH, HEIGHT), dpi=plot.DPI, facecolor=plot.SURFACE)
    ax = fig.add_axes([0, 0, 1, 1])  # one unit is one inch
    ax.axis("off")
    ax.set_xlim(0, WIDTH)
    ax.set_ylim(0, HEIGHT)

    ax.text(0.6, 4.75, "容器裡的程式呼叫 getppid 一秒鐘，host kernel 收到什麼？", fontsize=19,
            fontweight="bold", color=plot.INK, va="center")
    ax.text(0.6, 4.28, "用 bpftrace 在 host kernel 上計數，只計這個容器的行程。", fontsize=11.5,
            color=plot.INK2, va="center")
    for x, heading in COLUMNS:
        ax.text(x, 3.5, heading, fontsize=11, color=plot.INK2, va="center", ha="right")
    ax.plot([0.6, WIDTH - 0.6], [3.22, 3.22], color=plot.AXIS, linewidth=0.8)

    y = 2.78
    for key, label, colour in plot.RUNTIMES:
        run = by_runtime.get(key)
        if not run:
            continue
        getppid = sum(calls.get("getppid", 0) for calls in run["host_calls"].values())
        ax.add_patch(Circle((0.7, y), 0.07, color=colour))  # the mark that names the runtime
        ax.text(0.92, y, label, fontsize=15, color=plot.INK, va="center")
        ax.text(COLUMNS[0][0], y, f"{run['app_operations']:,}", fontsize=15, color=plot.INK,
                va="center", ha="right")
        ax.text(COLUMNS[1][0], y, f"{getppid:,}", fontsize=19, fontweight="bold", color=plot.INK,
                va="center", ha="right")
        ax.text(COLUMNS[2][0], y, f"{run['host_calls_total']:,}", fontsize=15, color=plot.INK,
                va="center", ha="right")
        y -= 0.62

    ax.text(0.6, 0.42, "每一列是一次 1 秒的追蹤。各 runtime 的速度不同，所以程式呼叫的次數不同。"
            f"資料：results/{args.results.name}", fontsize=9, color=plot.INK2, va="center")

    figures = args.results / "figures"
    figures.mkdir(exist_ok=True)
    fig.savefig(figures / "getppid.png", dpi=plot.DPI, facecolor=plot.SURFACE)
    print(f"wrote {figures / 'getppid.png'}")


if __name__ == "__main__":
    main()
