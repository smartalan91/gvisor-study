#!/usr/bin/env python3
"""Draw the figures and the result table for one benchmark run.

    python plot.py ../results/<name>

Reads <dir>/records.jsonl (written by bench.py) and writes <dir>/figures/*.png
and <dir>/summary.md. Needs matplotlib; runs on any platform.
"""
import argparse
import json
import math
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path as MplPath

SURFACE, INK, INK2, AXIS = "#ffffff", "#191919", "#666666", "#c2c2c2"
DPI = 200

# A runtime keeps its colour in every figure. The hues follow the charts of the ai-llm
# sub-topic (runc blue, systrap teal, KVM orange), so the group's slides read the same
# way throughout. The four colours were checked for colour-blind separation as a set;
# names are always printed next to the marks.
RUNTIMES = [
    ("runc", "runc", "#257de0"),
    ("runsc", "gVisor systrap", "#00b894"),
    ("runsc-kvm", "gVisor KVM", "#f47230"),
    ("kata", "Kata", "#6a4ce2"),
]

LOWER, HIGHER = "越低越好", "越高越好"
METRICS = {  # metric: (label, which direction is better)
    "cpu_matmul": ("CPU：矩陣乘法（對照組）", LOWER),
    "syscall_getppid": ("System call：getppid()", LOWER),
    "syscall_getppid_indirect": ("System call：syscall(SYS_getppid)", LOWER),
    "mmap_map": ("mmap + munmap（64 KiB，不寫入）", LOWER),
    "mmap_touch_page": ("mmap 後寫入：每個 page", LOWER),
    "files_openclose_rootfs": ("open + close：image rootfs", LOWER),
    "files_openclose_bind": ("open + close：bind mount", LOWER),
    "files_openclose_tmpfs": ("open + close：tmpfs", LOWER),
    "files_createunlink_rootfs": ("建立＋寫 4 KiB＋刪除：image rootfs", LOWER),
    "files_createunlink_bind": ("建立＋寫 4 KiB＋刪除：bind mount", LOWER),
    "files_createunlink_tmpfs": ("建立＋寫 4 KiB＋刪除：tmpfs", LOWER),
    "fio_seqwrite": ("fio 循序寫入（1 MiB）", HIGHER),
    "fio_seqread": ("fio 循序讀取（1 MiB）", HIGHER),
    "fio_randwrite": ("fio 隨機寫入（4 KiB）", HIGHER),
    "fio_randread": ("fio 隨機讀取（4 KiB）", HIGHER),
    "iperf_into_container": ("iperf3：傳入容器", HIGHER),
    "iperf_out_of_container": ("iperf3：從容器傳出", HIGHER),
    "http_keepalive_rps": ("nginx：keep-alive 連線", HIGHER),
    "http_keepalive_p50": ("nginx keep-alive：延遲中位數", LOWER),
    "http_keepalive_p99": ("nginx keep-alive：p99 延遲", LOWER),
    "http_newconn_rps": ("nginx：每個 request 新連線", HIGHER),
    "http_newconn_p50": ("nginx 新連線：延遲中位數", LOWER),
    "http_newconn_p99": ("nginx 新連線：p99 延遲", LOWER),
    "startup": ("啟動：docker run alpine true", LOWER),
    "mem_idle_total": ("閒置容器的 host 記憶體（PSS）", LOWER),
    "mem_idle_without_shim": ("閒置記憶體，不含 containerd shim", LOWER),
}

BAR_FIGURES = [  # file name, title, columns, metrics
    ("02_syscall_memory_cpu", "System call、記憶體配置與 CPU", 3,
     ["syscall_getppid", "syscall_getppid_indirect", "cpu_matmul", "mmap_map", "mmap_touch_page"]),
    ("03_files", "檔案操作：同一個動作，放在三種位置", 3,
     ["files_openclose_rootfs", "files_openclose_bind", "files_openclose_tmpfs",
      "files_createunlink_rootfs", "files_createunlink_bind", "files_createunlink_tmpfs"]),
    ("04_fio", "fio：bind mount 上的讀寫（host page cache 已熱）", 2,
     ["fio_seqread", "fio_seqwrite", "fio_randread", "fio_randwrite"]),
    ("05_network", "網路：iperf3 與 nginx（對端是 runc 容器）", 2,
     ["iperf_into_container", "iperf_out_of_container", "http_keepalive_rps",
      "http_newconn_rps", "http_keepalive_p99", "http_newconn_p99"]),
    ("06_startup_memory", "啟動時間與閒置記憶體", 2, ["startup", "mem_idle_total"]),
]

# Panels that share one scale, so bar lengths can be compared between them.
SHARED_SCALE_FIGURES = [
    ("slide_syscall_paths", "同一個 system call，兩種呼叫方式（兩張圖的刻度相同）", 2,
     ["syscall_getppid", "syscall_getppid_indirect"]),
]

OVERVIEW_ROWS = [  # group heading, metrics
    ("CPU", ["cpu_matmul"]),
    ("System call 與記憶體配置", ["syscall_getppid", "mmap_map", "mmap_touch_page"]),
    ("檔案", ["files_openclose_bind", "files_createunlink_bind", "files_createunlink_tmpfs",
              "fio_seqread", "fio_randread", "fio_randwrite"]),
    ("網路", ["iperf_into_container", "iperf_out_of_container", "http_keepalive_rps",
              "http_newconn_rps"]),
    ("啟動與記憶體", ["startup", "mem_idle_total"]),
]

SLIDE_ROWS = [  # the same table cut down to what fits on one slide
    ("運算", ["cpu_matmul"]),
    ("System call 與記憶體配置", ["syscall_getppid", "mmap_map"]),
    ("I/O", ["files_openclose_bind", "fio_randread", "http_keepalive_rps"]),
    ("啟動與記憶體", ["startup", "mem_idle_total"]),
]


# --------------------------------------------------------------------------- numbers

def sig3(x):
    """Three significant digits, never in scientific notation."""
    if x == 0:
        return "0"
    digits = max(0, 2 - math.floor(math.log10(abs(x))))
    return f"{x:,.{digits}f}"


def fmt(value, unit):
    """A measurement with a unit a person would choose."""
    if unit in ("ns", "ms", "s"):
        seconds = value * {"ns": 1e-9, "ms": 1e-3, "s": 1.0}[unit]
        for scale, name in ((1.0, "s"), (1e-3, "ms"), (1e-6, "µs"), (1e-9, "ns")):
            if seconds >= scale or name == "ns":
                return f"{sig3(seconds / scale)} {name}"
    if unit == "MiB/s" and value >= 1024:
        return f"{sig3(value / 1024)} GiB/s"
    if unit in ("IOPS", "req/s"):
        for scale, suffix in ((1e6, "M"), (1e3, "K")):
            if value >= scale:
                return f"{sig3(value / scale)}{suffix} {unit}"
    return f"{sig3(value)} {unit}"


def times(ratio):
    if ratio >= 9.95:
        return f"{ratio:,.0f}×"
    if ratio >= 0.95:
        return f"{ratio:.1f}×"
    return f"{ratio:.2f}×"


def cost_factor(metric, median, base):
    """How many times worse than runc: above 1 is slower, or more memory."""
    return median / base if METRICS[metric][1] == LOWER else base / median


def load(results_dir):
    values, units = {}, {}
    for line in (results_dir / "records.jsonl").read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if "error" in rec:
            continue
        values.setdefault(rec["metric"], {}).setdefault(rec["runtime"], []).append(rec["value"])
        units[rec["metric"]] = rec["unit"]
    return values, units


# --------------------------------------------------------------------------- bar figures

def rounded_bar(x1, y0, y1, rx, ry):
    """A horizontal bar from 0 to x1: square at the baseline, rounded at the data end."""
    rx = min(rx, x1)
    k = 0.5523  # control-point distance that makes a cubic Bezier follow a quarter circle
    M, L, C = MplPath.MOVETO, MplPath.LINETO, MplPath.CURVE4
    verts = [(0, y0), (x1 - rx, y0),
             (x1 - rx + k * rx, y0), (x1, y0 + ry - k * ry), (x1, y0 + ry),
             (x1, y1 - ry),
             (x1, y1 - ry + k * ry), (x1 - rx + k * rx, y1), (x1 - rx, y1),
             (0, y1), (0, y0)]
    return MplPath(verts, [M, L, C, C, C, L, C, C, C, L, MplPath.CLOSEPOLY])


def draw_bars(ax, width_in, height_in, metric, per_runtime, unit, top=None):
    """Draw one panel. `top` fixes the largest value on the axis, to share a scale between panels."""
    present = [rt for rt in RUNTIMES if per_runtime.get(rt[0])]
    medians = {key: statistics.median(per_runtime[key]) for key, _, _ in present}
    base = medians.get("runc")
    labels = {}
    for key, _, _ in present:
        labels[key] = fmt(medians[key], unit)
        if base and key != "runc":
            labels[key] += f" ({times(medians[key] / base)})"

    # Leave room at the right for the longest value label.
    label_in = max(len(text) for text in labels.values()) * 0.072 + 0.15
    if top is None:
        top = max(max(per_runtime[key]) for key, _, _ in present)
    xmax = top / (1 - min(0.65, label_in / width_in))
    rows = len(RUNTIMES)
    ax.set_xlim(0, xmax)
    ax.set_ylim(rows - 0.5, -0.5)

    x_per_in, y_per_in = xmax / width_in, rows / height_in
    half = 0.17 * y_per_in / 2           # bar thickness 0.17 in
    rx, ry = 0.042 * x_per_in, 0.042 * y_per_in  # corner radius 3 pt
    for row, (key, _, colour) in enumerate(RUNTIMES):
        if key not in medians:
            continue
        samples = per_runtime[key]
        ax.add_patch(PathPatch(rounded_bar(medians[key], row - half, row + half, rx, ry),
                               facecolor=colour, edgecolor="none"))
        if max(samples) > min(samples):
            ax.plot([min(samples), max(samples)], [row, row], color=INK, linewidth=1,
                    alpha=0.65, solid_capstyle="butt")
        ax.annotate(labels[key], xy=(max(samples), row), xytext=(5, 0),
                    textcoords="offset points", va="center", fontsize=8.5, color=INK)

    ax.set_yticks(range(rows), [label for _, label, _ in RUNTIMES], fontsize=8.5, color=INK)
    ax.tick_params(left=False, bottom=False, labelbottom=False, pad=6)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(AXIS)
    ax.set_facecolor(SURFACE)


def bar_figure(path, title, ncols, metrics, values, units, shared_scale=False):
    """Small multiples, one panel per metric. With shared_scale, bar lengths compare across panels."""
    metrics = [m for m in metrics if m in values]
    if not metrics:
        return False
    top = None
    if shared_scale:
        top = max(v for m in metrics for samples in values[m].values() for v in samples)
    nrows = math.ceil(len(metrics) / ncols)
    width, margin, gutter = 10.0, 0.25, 1.1          # inches; gutter holds the runtime names
    plot_h, head_h, gap_h = 0.27 * len(RUNTIMES), 0.55, 0.22
    cell_w, cell_h = (width - 2 * margin) / ncols, head_h + plot_h + gap_h
    top_h, bottom_h = 0.6, 0.42
    height = top_h + nrows * cell_h + bottom_h

    fig = plt.figure(figsize=(width, height), dpi=DPI, facecolor=SURFACE)
    fig.text(margin / width, 1 - 0.32 / height, title, fontsize=13, fontweight="bold",
             color=INK, va="center")
    for index, metric in enumerate(metrics):
        row, col = divmod(index, ncols)
        cell_x, cell_top = margin + col * cell_w, height - top_h - row * cell_h
        plot_w = cell_w - gutter - 0.2
        ax = fig.add_axes([(cell_x + gutter) / width, (cell_top - head_h - plot_h) / height,
                           plot_w / width, plot_h / height])
        label, better = METRICS[metric]
        count = max(len(v) for v in values[metric].values())
        fig.text(cell_x / width, (cell_top - 0.16) / height, label, fontsize=10,
                 fontweight="bold", color=INK, va="center")
        fig.text(cell_x / width, (cell_top - 0.37) / height, f"{better} · 每個 runtime 量 {count} 次",
                 fontsize=8.5, color=INK2, va="center")
        draw_bars(ax, plot_w, plot_h, metric, values[metric], units[metric], top)
    fig.text(margin / width, 0.2 / height,
             "長條是中位數，細線是各次量測的最小到最大值，括號內是相對於 runc 的倍數。"
             "每個容器限制 2 CPU、2 GiB。",
             fontsize=8, color=INK2, va="center")
    fig.savefig(path, dpi=DPI, facecolor=SURFACE)
    plt.close(fig)
    return True


# --------------------------------------------------------------------------- overview

# Blue: better than runc. Grey: the same. Red: worse.
DIVERGING = LinearSegmentedColormap.from_list("cost", ["#1b64be", "#efefef", "#ec4647"])
FULL_SCALE = 6.0  # the colour saturates at 2**6 = 64 times


def cost_colour(factor):
    t = max(-1.0, min(1.0, math.log2(factor) / FULL_SCALE))
    return DIVERGING((t + 1) / 2)


def ink_on(rgba):
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgba[:3]]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return "#ffffff" if luminance < 0.3 else INK


OVERVIEW_WORDS = {
    "title": "各 runtime 相對於 runc 的成本倍數",
    "subtitle": "大於 1 表示比 runc 慢或占用更多；吞吐量類的指標用 runc ÷ 該 runtime 計算。各次量測的中位數。",
    "base": "runc 的量測值",
    "scale": ("比 runc 好", "1×（同 runc）", "比 runc 差"),
}


def overview_figure(path, values, units, rows, base=RUNTIMES[0], columns=RUNTIMES[1:], words=OVERVIEW_WORDS):
    """A table of cost factors: each column's median against the base's, coloured by size.

    base and columns are (key, label, colour) triples; a column without a colour gets no dot.
    """
    groups = [(name, [m for m in metrics if values.get(m, {}).get(base[0])])
              for name, metrics in rows]
    groups = [(name, metrics) for name, metrics in groups if metrics]
    others = [rt for rt in columns if any(rt[0] in values[m] for _, ms in groups for m in ms)]
    if not groups or not others:
        return False

    width, row_h, group_h = 10.0, 0.33, 0.36       # inches
    x_label, x_base, x_cells = 0.3, 5.25, 5.45
    cell_w = (width - 0.3 - x_cells) / len(others)
    top_h, head_h, bottom_h = 0.95, 0.4, 0.95
    height = (top_h + head_h + bottom_h + sum(group_h + row_h * len(ms) for _, ms in groups))

    fig = plt.figure(figsize=(width, height), dpi=DPI, facecolor=SURFACE)
    ax = fig.add_axes([0, 0, 1, 1])  # one unit is one inch
    ax.axis("off")
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    renderer = fig.canvas.get_renderer()

    def swatch_before(text, colour):
        """A colour dot just left of a piece of text: the mark that names the series."""
        if colour:
            left = text.get_window_extent(renderer).x0 / fig.dpi
            ax.add_patch(Circle((left - 0.13, text.get_position()[1]), 0.05, color=colour))

    ax.text(x_label, height - 0.35, words["title"], fontsize=13,
            fontweight="bold", color=INK, va="center")
    ax.text(x_label, height - 0.66, words["subtitle"], fontsize=8.5, color=INK2, va="center")

    y = height - top_h - head_h / 2
    swatch_before(ax.text(x_base, y, words["base"], fontsize=9, color=INK, va="center",
                          ha="right"), base[2])
    for i, (_, label, colour) in enumerate(others):
        swatch_before(ax.text(x_cells + (i + 0.5) * cell_w + 0.09, y, label, fontsize=9,
                              color=INK, va="center", ha="center"), colour)

    y = height - top_h - head_h
    for name, metrics in groups:
        ax.text(x_label, y - group_h * 0.6, name, fontsize=8.5, fontweight="bold",
                color=INK2, va="center")
        y -= group_h
        for metric in metrics:
            reference = statistics.median(values[metric][base[0]])
            mid = y - row_h / 2
            ax.text(x_label + 0.12, mid, METRICS[metric][0], fontsize=9.5, color=INK, va="center")
            ax.text(x_base, mid, fmt(reference, units[metric]), fontsize=9, color=INK2,
                    va="center", ha="right")
            for i, (key, _, _) in enumerate(others):
                samples = values[metric].get(key)
                if not samples:
                    continue
                factor = cost_factor(metric, statistics.median(samples), reference)
                colour = cost_colour(factor)
                # 0.03 in of surface on each side separates neighbouring cells
                ax.add_patch(Rectangle((x_cells + i * cell_w + 0.03, y - row_h + 0.03),
                                       cell_w - 0.06, row_h - 0.06, facecolor=colour,
                                       edgecolor="none"))
                ax.text(x_cells + (i + 0.5) * cell_w, mid, times(factor), fontsize=10,
                        fontweight="bold", color=ink_on(colour), va="center", ha="center")
            y -= row_h

    # Colour scale
    x0, x1, y0, y1 = x_cells + 0.03, width - 0.33, 0.52, 0.64
    ax.imshow(np.linspace(0, 1, 256)[None, :], extent=(x0, x1, y0, y1), cmap=DIVERGING,
              aspect="auto", interpolation="bilinear")
    better, same, worse = words["scale"]
    for exponent, text in ((-6, "1/64×"), (-3, "1/8×"), (0, same), (3, "8×"), (6, "64× 以上")):
        x = x0 + (exponent + FULL_SCALE) / (2 * FULL_SCALE) * (x1 - x0)
        align = "left" if exponent == -6 else "right" if exponent == 6 else "center"
        ax.text(x, y0 - 0.14, text, fontsize=8, color=INK2, va="center", ha=align)
    ax.text(x0, y1 + 0.14, better, fontsize=8, color=INK2, va="center", ha="left")
    ax.text(x1, y1 + 0.14, worse, fontsize=8, color=INK2, va="center", ha="right")
    ax.text(x_label, 0.58, "每個容器限制 2 CPU、2 GiB。", fontsize=8, color=INK2, va="center")

    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    fig.savefig(path, dpi=DPI, facecolor=SURFACE)
    plt.close(fig)
    return True


# --------------------------------------------------------------------------- table

def write_table(path, values, units, title):
    lines = [f"# {title}", "",
             "各次量測的中位數。括號內是相對於 runc 的倍數（同一個單位直接相除，不分方向）。", "",
             "| 指標 | 方向 | 次數 | " + " | ".join(label for _, label, _ in RUNTIMES) + " |",
             "|---|---|---|" + "---|" * len(RUNTIMES)]
    for metric, (label, better) in METRICS.items():
        if metric not in values:
            continue
        per_runtime = values[metric]
        base = statistics.median(per_runtime["runc"]) if per_runtime.get("runc") else None
        cells = []
        for key, _, _ in RUNTIMES:
            if not per_runtime.get(key):
                cells.append("—")
                continue
            median = statistics.median(per_runtime[key])
            cell = fmt(median, units[metric])
            if base and key != "runc":
                cell += f" ({times(median / base)})"
            cells.append(cell)
        count = max(len(v) for v in per_runtime.values())
        lines.append(f"| {label} | {better} | {count} | " + " | ".join(cells) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def use_chinese_font():
    """Use a typeface that has Chinese glyphs: the first of these that is installed."""
    installed = {f.name for f in font_manager.fontManager.ttflist}
    wanted = ["Microsoft JhengHei", "PingFang TC", "Heiti TC", "Noto Sans CJK TC", "Noto Sans TC"]
    plt.rcParams["font.family"] = [f for f in wanted if f in installed][:1] + ["DejaVu Sans"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", type=Path, help="directory holding records.jsonl")
    args = parser.parse_args()

    use_chinese_font()
    values, units = load(args.results)
    figures = args.results / "figures"
    figures.mkdir(exist_ok=True)
    written = []
    for name, rows in (("01_overview", OVERVIEW_ROWS), ("slide_overview", SLIDE_ROWS)):
        if overview_figure(figures / f"{name}.png", values, units, rows):
            written.append(f"{name}.png")
    for shared, specs in ((False, BAR_FIGURES), (True, SHARED_SCALE_FIGURES)):
        for name, title, ncols, metrics in specs:
            if bar_figure(figures / f"{name}.png", title, ncols, metrics, values, units, shared):
                written.append(f"{name}.png")
    write_table(args.results / "summary.md", values, units, f"量測結果：{args.results.name}")
    print(f"wrote {len(written)} figures to {figures} and {args.results / 'summary.md'}")


if __name__ == "__main__":
    main()
