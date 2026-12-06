#!/usr/bin/env python3
"""Build the benchmark slides for the 8 December talk.

    python build_slides.py [--font NAME]

Reads ../results/2026-12-03-round1/records.jsonl and
../results/2026-12-03-ablation-probe/output.txt. Writes the charts to slides/*.png
and four slides, laid out like the group's deck and with the speaker notes, to
slides/benchmark-slides.pptx. Needs matplotlib and python-pptx.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "run"))

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import PathPatch, Rectangle  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE  # noqa: E402
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

import plot  # noqa: E402  (benchmark/run/plot.py)

ROUND = HERE.parent / "results" / "2026-12-03-round1"
PROBE = HERE.parent / "results" / "2026-12-03-ablation-probe" / "output.txt"
OUT = HERE / "slides"
DPI = 300
COLOUR = {key: colour for key, _, colour in plot.RUNTIMES}
INK, INK2 = plot.INK, plot.INK2
SURFACE = "#fefefe"  # the colour of the cards the charts sit on


# --------------------------------------------------------------------------- charts

TABLE_ROWS = [  # one list per group; groups are separated by a small gap
    [("cpu_matmul", "Matrix multiply (CPU only)")],
    [("syscall_getppid", "System call: getppid()"),
     ("mmap_map", "mmap + munmap")],
    [("files_openclose_bind", "open + close, bind mount"),
     ("fio_randread", "fio random read, 4 KiB"),
     ("http_keepalive_rps", "nginx, keep-alive")],
    [("startup", "Startup: docker run"),
     ("mem_idle_total", "Idle memory (host PSS)")],
]
TABLE_COLUMNS = [("runsc", "gVisor\nsystrap"), ("runsc-kvm", "gVisor\nKVM"), ("kata", "Kata\nContainers")]


def cost_table(path, values, units):
    """Each runtime's cost relative to runc, as a coloured table."""
    width, row_h, gap_h, head_h, foot_h = 5.75, 0.32, 0.085, 0.56, 0.56   # inches
    x_label, x_base, x_cells = 0.12, 3.02, 3.14
    cell_w = (width - 0.1 - x_cells) / len(TABLE_COLUMNS)
    rows = sum(len(group) for group in TABLE_ROWS)
    height = head_h + rows * row_h + (len(TABLE_ROWS) - 1) * gap_h + foot_h

    fig = plt.figure(figsize=(width, height), dpi=DPI, facecolor=SURFACE)
    ax = fig.add_axes([0, 0, 1, 1])  # one unit is one inch
    ax.axis("off")

    # Column heads, each underlined in its runtime's colour.
    y_rule = height - head_h + 0.08
    ax.text(x_base, y_rule + 0.07, "runc\n(measured)", fontsize=9, color=INK, ha="right",
            va="bottom", linespacing=1.15)
    ax.plot([x_base - 0.78, x_base], [y_rule, y_rule], color=COLOUR["runc"], linewidth=2.2,
            solid_capstyle="butt")
    for i, (key, label) in enumerate(TABLE_COLUMNS):
        x0 = x_cells + i * cell_w
        ax.text(x0 + cell_w / 2, y_rule + 0.07, label, fontsize=9, color=INK, ha="center",
                va="bottom", linespacing=1.15)
        ax.plot([x0 + 0.03, x0 + cell_w - 0.03], [y_rule, y_rule], color=COLOUR[key],
                linewidth=2.2, solid_capstyle="butt")

    y = height - head_h
    for group in TABLE_ROWS:
        for metric, label in group:
            base = statistics.median(values[metric]["runc"])
            mid = y - row_h / 2
            ax.text(x_label, mid, label, fontsize=10, color=INK, va="center")
            ax.text(x_base, mid, plot.fmt(base, units[metric]), fontsize=9.5, color=INK2,
                    va="center", ha="right")
            for i, (key, _) in enumerate(TABLE_COLUMNS):
                factor = plot.cost_factor(metric, statistics.median(values[metric][key]), base)
                colour = plot.cost_colour(factor)
                ax.add_patch(Rectangle((x_cells + i * cell_w + 0.03, y - row_h + 0.03),
                                       cell_w - 0.06, row_h - 0.06, facecolor=colour,
                                       edgecolor="none"))
                ax.text(x_cells + (i + 0.5) * cell_w, mid, plot.times(factor), fontsize=11.5,
                        fontweight="bold", color=plot.ink_on(colour), va="center", ha="center")
            y -= row_h
        y -= gap_h

    # Colour scale, under the coloured columns.
    x0, x1, y0, y1 = x_cells + 0.03, width - 0.13, 0.27, 0.36
    ax.imshow(np.linspace(0, 1, 256)[None, :], extent=(x0, x1, y0, y1), cmap=plot.DIVERGING,
              aspect="auto", interpolation="bilinear")
    for position, text, align in ((x0, "cheaper than runc", "left"),
                                  ((x0 + x1) / 2, "1×", "center"),
                                  (x1, "64× or more", "right")):
        ax.text(position, y0 - 0.13, text, fontsize=8, color=INK2, va="center", ha=align)
    ax.text(x_label, (y0 + y1) / 2, "Cost factor: how many times slower,", fontsize=8.5,
            color=INK2, va="center")
    ax.text(x_label, y0 - 0.13, "or bigger, than runc. Medians.", fontsize=8.5, color=INK2,
            va="center")

    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    fig.savefig(path, dpi=DPI, facecolor=SURFACE)
    plt.close(fig)


def load_probe(path):
    """{(runtime, bench): [ns, ...]} from the output of the ablation probe."""
    samples = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split(" ", 2)
        if len(parts) == 3 and parts[2].startswith("{"):
            rec = json.loads(parts[2])
            value = rec.get("ns_per_call", rec.get("ns_per_op"))
            samples.setdefault((parts[0], rec["bench"]), []).append(value)
    return samples


def tint(colour, share=0.45):
    """The colour mixed with the surface: the same series, in a configuration that is not the default."""
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(c * share + 255 * (1 - share)):02x}" for c in rgb)


def bar_chart(path, rows, unit, pitch, gutter, label_room, emphasise=False):
    """Horizontal bars with the value written at the end of each.

    rows: (label, colour, samples). Bars are medians; the first row is the baseline for
    the ratios. The spread between runs is too small to draw at this size. Lengths are
    in inches: `pitch` between bars, `gutter` for the names, `label_room` for the values.
    The figure is drawn 3.7 in wide and shown 4.3 in wide, so 11 pt reads as 13 pt.
    """
    width = 3.7
    height = pitch * len(rows) + 0.1
    plot_w, plot_h = width - gutter - 0.05, pitch * len(rows)
    fig = plt.figure(figsize=(width, height), dpi=DPI, facecolor=SURFACE)
    ax = fig.add_axes([gutter / width, 0.05 / height, plot_w / width, plot_h / height])

    medians = [statistics.median(samples) for _, _, samples in rows]
    xmax = max(medians) / (1 - label_room / plot_w)
    ax.set_xlim(0, xmax)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    x_per_in, y_per_in = xmax / plot_w, len(rows) / plot_h
    half = 0.26 * y_per_in / 2                     # bar thickness 0.26 in
    rx, ry = 0.05 * x_per_in, 0.05 * y_per_in      # corner radius
    for row, ((_, colour, _), median) in enumerate(zip(rows, medians)):
        ax.add_patch(PathPatch(plot.rounded_bar(median, row - half, row + half, rx, ry),
                               facecolor=colour, edgecolor="none"))
        label = plot.fmt(median, unit)
        if row:
            label += f"  ({plot.times(median / medians[0])})"
        ax.annotate(label, xy=(median, row), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=11, color=INK,
                    fontweight="bold" if row and emphasise else "normal")
    ax.set_yticks(range(len(rows)), [label for label, _, _ in rows], fontsize=11, color=INK,
                  linespacing=1.15)
    ax.tick_params(left=False, bottom=False, labelbottom=False, pad=6)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(plot.AXIS)
    ax.set_facecolor(SURFACE)
    fig.savefig(path, dpi=DPI, facecolor=SURFACE)
    plt.close(fig)


# --------------------------------------------------------------------------- slides

# Taken from the group's deck: 16:9, Instrument Sans, pale blue page, white cards.
PAGE, CARD = "E8F0FE", "FEFEFE"
TEXT, TEXT2 = "202124", "5A5A5A"
FONT = "Instrument Sans"


def rgb(colour):
    """An RGBColor from '#rrggbb', 'RRGGBB' or a matplotlib RGBA tuple."""
    if not isinstance(colour, str):
        colour = "".join(f"{round(c * 255):02x}" for c in colour[:3])
    return RGBColor.from_string(colour.lstrip("#").upper())


def block(slide, x, y, w, h, fill=CARD, radius=0.12, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    item = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        item.adjustments[0] = min(0.5, radius / min(w, h))
    item.fill.solid()
    item.fill.fore_color.rgb = rgb(fill)
    item.line.fill.background()
    item.shadow.inherit = False
    return item


def text(slide, x, y, w, h, paragraphs, size=12, colour=TEXT, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.1):
    """A text box holding one paragraph per string."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    for index, line in enumerate([paragraphs] if isinstance(paragraphs, str) else paragraphs):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.alignment = align
        para.line_spacing = spacing
        run = para.add_run()
        run.text = line
        run.font.name = FONT
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = rgb(colour)
    return box


def new_slide(deck, title, notes):
    slide = deck.slides.add_slide(deck.slide_layouts[6])  # blank
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(PAGE)
    text(slide, 0.45, 0.3, 9.1, 0.5, title, size=24, anchor=MSO_ANCHOR.MIDDLE)
    slide.notes_slide.notes_text_frame.text = notes
    return slide


def slide_runtimes(deck):
    slide = new_slide(deck, "What does gVisor's isolation cost?", NOTES[0])
    text(slide, 0.45, 0.92, 9.1, 0.3,
         "The best-known numbers are from 2019. gVisor has changed since, so we measured again.",
         size=13, colour=TEXT2)

    block(slide, 0.4, 1.5, 9.2, 3.2)
    text(slide, 0.7, 1.68, 8.6, 0.3, "Four runtimes, one image. Who handles a system call?",
         size=12, colour=TEXT2)
    rows = [("runc", "runc", "The host kernel (our baseline)"),
            ("runsc", "gVisor systrap", "Sentry, a kernel in user space. Traps calls with seccomp"),
            ("runsc-kvm", "gVisor KVM", "Sentry. Traps calls with hardware virtualization"),
            ("kata", "Kata Containers", "A guest kernel, inside a small VM")]
    for index, (key, name, handler) in enumerate(rows):
        y = 2.2 + index * 0.6
        block(slide, 0.72, y + 0.07, 0.16, 0.16, fill=COLOUR[key], shape=MSO_SHAPE.OVAL)
        text(slide, 1.05, y, 2.3, 0.32, name, size=16, bold=True, anchor=MSO_ANCHOR.MIDDLE)
        text(slide, 3.45, y, 6.0, 0.32, handler, size=14, anchor=MSO_ANCHOR.MIDDLE)

    text(slide, 0.45, 4.9, 9.1, 0.3,
         "2 CPUs and 2 GiB per container. 500 samples, medians. WSL2, runsc release-20261130.0, Kata 4.4.0.",
         size=10.5, colour=TEXT2)


COST_ROWS = [  # metric, what the audience reads, what was measured
    ("cpu_matmul", "Pure compute", "matrix multiply"),
    ("syscall_getppid", "One system call", "getppid()"),
    ("files_openclose_bind", "Open a file on the host", "open + close, bind mount"),
    ("http_keepalive_rps", "Serve web requests", "nginx, keep-alive"),
]
COST_COLUMNS = [("runsc", ["gVisor", "systrap"]), ("runsc-kvm", ["gVisor", "KVM"]),
                ("kata", ["Kata", "Containers"])]


def slide_costs(deck, values, units):
    slide = new_slide(deck, "Compute is free; system calls and I/O are not", NOTES[1])
    block(slide, 0.4, 1.0, 9.2, 3.55)

    cell_w, cell_h, pitch = 1.15, 0.56, 0.66
    x_cells = [5.8 + i * (cell_w + 0.07) for i in range(len(COST_COLUMNS))]
    heads = [(4.4, 1.15, "runc", ["runc", "(measured)"], PP_ALIGN.RIGHT)]
    heads += [(x, cell_w, key, label, PP_ALIGN.CENTER) for x, (key, label) in zip(x_cells, COST_COLUMNS)]
    for x, w, key, label, align in heads:
        text(slide, x, 1.14, w, 0.44, label, size=11, align=align, anchor=MSO_ANCHOR.BOTTOM, spacing=1.0)
        block(slide, x, 1.63, w, 0.035, fill=COLOUR[key], shape=MSO_SHAPE.RECTANGLE)

    for index, (metric, label, detail) in enumerate(COST_ROWS):
        y = 1.8 + index * pitch
        base = statistics.median(values[metric]["runc"])
        text(slide, 0.7, y + 0.02, 3.6, 0.3, label, size=15)
        text(slide, 0.7, y + 0.32, 3.6, 0.22, detail, size=10.5, colour=TEXT2)
        text(slide, 4.4, y, 1.15, cell_h, plot.fmt(base, units[metric]), size=12, colour=TEXT2,
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
        for x, (key, _) in zip(x_cells, COST_COLUMNS):
            factor = plot.cost_factor(metric, statistics.median(values[metric][key]), base)
            colour = plot.cost_colour(factor)
            block(slide, x, y, cell_w, cell_h, fill=colour, radius=0.05)
            text(slide, x, y, cell_w, cell_h, plot.times(factor), size=18, bold=True,
                 colour=plot.ink_on(colour), align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

    text(slide, 0.45, 4.72, 9.1, 0.5,
         ["Each cell: how many times slower than runc (medians).",
          "Everything ran inside WSL2, so gVisor KVM and Kata use nested virtualization here."],
         size=10.5, colour=TEXT2, spacing=1.2)


def chart_cards(slide, cards, footer):
    """Two cards side by side, each a heading, what was measured and one chart; one line below."""
    for x, (heading, detail, picture) in zip((0.4, 5.1), cards):
        block(slide, x, 1.0, 4.5, 3.55)
        text(slide, x + 0.22, 1.16, 4.1, 0.3, heading, size=14, bold=True)
        text(slide, x + 0.22, 1.5, 4.1, 0.26, detail, size=11, colour=TEXT2)
        slide.shapes.add_picture(str(OUT / picture), Inches(x + 0.1), Inches(1.95), width=Inches(4.3))
    text(slide, 0.45, 4.72, 9.1, 0.3, footer, size=10.5, colour=TEXT2)


def slide_startup(deck):
    slide = new_slide(deck, "gVisor starts like a container; Kata starts like a VM", NOTES[2])
    chart_cards(slide, [
        ("Start and stop one container", "docker run alpine true", "startup.png"),
        ("Memory held by an idle container", "host PSS, runtime processes included", "idle_memory.png"),
    ], "An idle gVisor sandbox holds about 44 MiB more than runc. A Kata VM holds about 237 MiB more.")


def slide_mechanisms(deck):
    slide = new_slide(deck, "Two 2023 changes, checked by switching them off", NOTES[3])
    chart_cards(slide, [
        ("systrap patches system call instructions", "Cost of one getppid() call", "syscall_patching.png"),
        ("directfs: the Sentry opens host files itself", "Open + close a file on a bind mount", "directfs.png"),
    ], "Next, by 20 December: the remaining configuration switches, and which host system calls gVisor makes.")


NOTES = [
    "我負責量 gVisor 的效能代價。最常被引用的數字來自 2019 年的論文，之後 gVisor 換了預設的 platform，"
    "也改了存取檔案的方式，所以我們在現在的版本上重量。比較四個 runtime，差別在 system call 由誰處理："
    "runc 交給 host kernel，gVisor 交給使用者空間的 Sentry，Kata 交給 VM 裡的 guest kernel。",

    "這張表是各 runtime 比 runc 慢幾倍，越紅越慢。第一列是純運算，四個 runtime 一樣快，"
    "因為運算不經過 Sentry。但只要做 system call 或 I/O，gVisor 就要付出代價："
    "一次 system call 是 5 到 10 倍，在 host 上開一個檔案是 6 到 19 倍，nginx 的吞吐量只剩 runc 的一到兩成。"
    "Kata 則相反，system call 很快，碰到 host 的檔案就很慢。"
    "這些都是在 WSL2 裡量的，gVisor KVM 和 Kata 是巢狀虛擬化。",

    "啟動和記憶體是 gVisor 的優勢。gVisor 啟動一個容器和 runc 一樣是半秒，閒置時只多佔 44 MiB。"
    "Kata 要開一台 VM，啟動要 3 秒多，記憶體要 249 MiB。"
    "所以 sandbox 開得又多又短的時候，這個差距會很明顯。",

    "最後找代價的來源，方法是把 gVisor 的功能關掉再量一次。左邊是 system call："
    "systrap 會把程式裡固定的一段指令改寫成直接跳進 Sentry，預設是 runc 的 10 倍；"
    "把改寫關掉就變成 25 倍。右邊是開檔：預設是 5.8 倍，把 directfs 關掉變成 109 倍，"
    "2019 年的論文量到的是 216 倍。所以這兩項改進確實有效。"
    "接下來會把其他設定也逐一對照，並統計 gVisor 實際對 host 發出哪些 system call。",
]


def main():
    global FONT
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--font", default=FONT,
                        help="typeface of the slide text (default: the deck's, %(default)s)")
    FONT = parser.parse_args().font
    plt.rcParams["font.family"] = ["Arial", "DejaVu Sans"]
    OUT.mkdir(exist_ok=True)
    values, units = plot.load(ROUND)
    probe = load_probe(PROBE)

    # The full table is not on a slide; it is there for questions and for other sub-topics.
    cost_table(OUT / "cost_table.png", values, units)

    names = [(key, label, colour) for key, label, colour in plot.RUNTIMES]
    for metric, name in (("startup", "startup.png"), ("mem_idle_total", "idle_memory.png")):
        bar_chart(OUT / name, [(label, colour, values[metric][key]) for key, label, colour in names],
                  units[metric], pitch=0.5, gutter=1.25, label_room=1.2)

    # runc and gVisor as shipped are the round-1 medians, the same numbers as in the table.
    # The switched-off runs are from the ablation probe (3 runs of 2 s each); its own
    # as-shipped runs agree with round 1 to within 2%.
    gvisor = COLOUR["runsc"]
    for metric, off_runtime, off_label, name in (
            ("syscall_getppid", "runsc-nopatch", "gVisor\npatching off", "syscall_patching.png"),
            ("files_openclose_bind", "runsc-nodirectfs", "gVisor\ndirectfs off", "directfs.png")):
        bar_chart(OUT / name, [
            ("runc", COLOUR["runc"], values[metric]["runc"]),
            ("gVisor\nas shipped", gvisor, values[metric]["runsc"]),
            (off_label, tint(gvisor), probe[(off_runtime, metric)]),
        ], "ns", pitch=0.66, gutter=1.05, label_room=1.3, emphasise=True)

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(10), Inches(5.625)
    slide_runtimes(deck)
    slide_costs(deck, values, units)
    slide_startup(deck)
    slide_mechanisms(deck)
    deck.save(OUT / "benchmark-slides.pptx")
    print(f"wrote 5 charts and benchmark-slides.pptx to {OUT}")


if __name__ == "__main__":
    main()
