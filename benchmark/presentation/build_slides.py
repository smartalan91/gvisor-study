#!/usr/bin/env python3
"""Build the benchmark slides for the 8 December talk.

    python build_slides.py [--font NAME]

Reads ../results/2026-12-03-round1/records.jsonl and
../results/2026-12-03-ablation-probe/output.txt. Writes the charts to slides/*.png
and three slides, laid out like the group's deck and with the speaker notes, to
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


def switch_chart(path, rows):
    """Three bars: runc, gVisor as shipped, gVisor with one feature switched off.

    rows: (label, colour, samples in ns). Bars are medians; the first row is the baseline
    for the ratios. The spread between runs is too small to draw at this size.
    """
    width, pitch, gutter, label_room = 4.3, 0.5, 1.5, 1.12   # inches
    height = pitch * len(rows) + 0.1
    plot_w, plot_h = width - gutter - 0.05, pitch * len(rows)
    fig = plt.figure(figsize=(width, height), dpi=DPI, facecolor=SURFACE)
    ax = fig.add_axes([gutter / width, 0.05 / height, plot_w / width, plot_h / height])

    medians = [statistics.median(samples) for _, _, samples in rows]
    xmax = max(medians) / (1 - label_room / plot_w)
    ax.set_xlim(0, xmax)
    ax.set_ylim(len(rows) - 0.5, -0.5)
    x_per_in, y_per_in = xmax / plot_w, len(rows) / plot_h
    half = 0.24 * y_per_in / 2                     # bar thickness 0.24 in
    rx, ry = 0.05 * x_per_in, 0.05 * y_per_in      # corner radius
    for row, ((_, colour, _), median) in enumerate(zip(rows, medians)):
        ax.add_patch(PathPatch(plot.rounded_bar(median, row - half, row + half, rx, ry),
                               facecolor=colour, edgecolor="none"))
        label = plot.fmt(median, "ns")
        if row:
            label += f"  ({plot.times(median / medians[0])})"
        ax.annotate(label, xy=(median, row), xytext=(6, 0), textcoords="offset points",
                    va="center", fontsize=10, color=INK,
                    fontweight="bold" if row else "normal")
    ax.set_yticks(range(len(rows)), [label for label, _, _ in rows], fontsize=10, color=INK)
    ax.tick_params(left=False, bottom=False, labelbottom=False, pad=6)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(plot.AXIS)
    ax.set_facecolor(SURFACE)
    fig.savefig(path, dpi=DPI, facecolor=SURFACE)
    plt.close(fig)


# --------------------------------------------------------------------------- slides

# Taken from the group's deck: 16:9, Instrument Sans, pale blue page, white cards,
# pale yellow for emphasis.
PAGE, CARD, MARK = "E8F0FE", "FEFEFE", "FFFFBE"
TEXT, TEXT2 = "202124", "5A5A5A"
FONT = "Instrument Sans"


def rgb(hex6):
    return RGBColor.from_string(hex6.lstrip("#").upper())


def card(slide, x, y, w, h, fill=CARD, radius=0.12):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                                   Inches(w), Inches(h))
    shape.adjustments[0] = min(0.5, radius / min(w, h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def dot(slide, x, y, size, colour):
    shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(size), Inches(size))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(colour)
    shape.line.fill.background()
    shape.shadow.inherit = False


def text(slide, x, y, w, h, paragraphs, size=12, colour=TEXT, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.1):
    """A text box. paragraphs: a string, or a list of strings or of lists of (text, bold) runs."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    if isinstance(paragraphs, str):
        paragraphs = [paragraphs]
    for index, runs in enumerate(paragraphs):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.alignment = align
        para.line_spacing = spacing
        for run_text, run_bold in ([(runs, bold)] if isinstance(runs, str) else runs):
            run = para.add_run()
            run.text = run_text
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.bold = run_bold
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


def slide_setup(deck):
    slide = new_slide(deck, "What does gVisor's isolation cost?", NOTES[0])

    card(slide, 0.4, 1.0, 5.75, 3.4)
    text(slide, 0.62, 1.16, 5.3, 0.3, "Same image, four runtimes. Who handles a system call?",
         size=12, colour=TEXT2)
    rows = [("runc", "runc", "The host kernel. This is the baseline."),
            ("runsc", "gVisor systrap", "Sentry, in user space. Calls are trapped with seccomp."),
            ("runsc-kvm", "gVisor KVM", "Sentry, in user space. Calls are trapped with hardware virtualization."),
            ("kata", "Kata Containers", "A guest kernel, inside a small VM.")]
    for index, (key, name, handler) in enumerate(rows):
        y = 1.7 + index * 0.7
        dot(slide, 0.64, y + 0.06, 0.14, COLOUR[key])
        text(slide, 0.9, y, 1.75, 0.3, name, size=14, bold=True)
        text(slide, 2.65, y + 0.01, 3.35, 0.56, handler, size=12)

    card(slide, 6.35, 1.0, 3.25, 1.95)
    text(slide, 6.55, 1.16, 2.9, 0.3, "Seven things measured", size=12, colour=TEXT2)
    text(slide, 6.55, 1.52, 1.5, 1.3, ["System calls", "Memory mapping", "File operations", "Network"],
         size=12, spacing=1.3)
    text(slide, 8.1, 1.52, 1.4, 1.3, ["CPU", "Startup time", "Idle memory"], size=12, spacing=1.3)

    card(slide, 6.35, 3.1, 3.25, 1.3)
    text(slide, 6.55, 3.24, 2.9, 0.3, "Setup", size=12, colour=TEXT2)
    text(slide, 6.55, 3.56, 2.95, 0.8,
         ["WSL2, Ubuntu 24.04, Docker 29", "runsc release-20261130.0, Kata 4.4.0",
          "2 CPUs and 2 GiB per container"], size=10.5, spacing=1.2)

    card(slide, 0.4, 4.58, 9.2, 0.62, fill=MARK)
    text(slide, 0.62, 4.58, 8.8, 0.62,
         [[("The best-known numbers are from a 2019 paper. ", True),
           ("gVisor has since changed its default platform and how it reaches files, "
            "so we measured again: 500 samples, medians of 3 to 20 runs.", False)]],
         size=12, anchor=MSO_ANCHOR.MIDDLE)


def slide_overview(deck):
    slide = new_slide(deck, "Compute is free; system calls and I/O are not", NOTES[1])

    card(slide, 0.4, 1.0, 5.95, 4.02)
    slide.shapes.add_picture(str(OUT / "cost_table.png"), Inches(0.5), Inches(1.04), width=Inches(5.75))

    points = [("1.0×", 0.85, "Pure compute costs nothing extra, on any runtime."),
              ("3–19×", 1.15, "gVisor on system calls and I/O. nginx keeps 9–21% of runc's throughput."),
              ("+44 MiB", 1.4, "gVisor starts as fast as runc and adds 44 MiB. Kata needs 3.4 s and 249 MiB.")]
    for index, (figure, chip_w, sentence) in enumerate(points):
        y = 1.0 + index * 1.37
        card(slide, 6.55, y, 3.05, 1.28)
        card(slide, 6.72, y + 0.15, chip_w, 0.42, fill=MARK, radius=0.08)
        text(slide, 6.72, y + 0.15, chip_w, 0.42, figure, size=18, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(slide, 6.72, y + 0.66, 2.75, 0.56, sentence, size=11)

    text(slide, 0.45, 5.13, 9.1, 0.3,
         "Everything ran inside WSL2, so gVisor KVM and Kata use nested virtualization here.",
         size=10, colour=TEXT2, anchor=MSO_ANCHOR.MIDDLE)


def slide_mechanisms(deck):
    slide = new_slide(deck, "Two 2023 changes, checked by switching them off", NOTES[2])

    cards = [
        (0.4, "systrap patches system call instructions", "Cost of one getppid() call",
         "syscall_patching.png",
         "systrap rewrites “mov $N,%eax; syscall” into a jump to the Sentry. "
         "A call made through syscall() does not match, and also costs 25×."),
        (5.1, "directfs lets the Sentry open host files itself", "open + close of a file on a bind mount",
         "directfs.png",
         "A 2019 paper measured 216× through the Gofer, on bare metal. "
         "Different hardware and platform, so compare the magnitude only."),
    ]
    for x, heading, sub, picture, note in cards:
        card(slide, x, 1.0, 4.5, 3.5)
        text(slide, x + 0.2, 1.14, 4.1, 0.3, heading, size=14, bold=True)
        text(slide, x + 0.2, 1.47, 4.1, 0.26, sub, size=11, colour=TEXT2)
        slide.shapes.add_picture(str(OUT / picture), Inches(x + 0.1), Inches(1.84), width=Inches(4.3))
        text(slide, x + 0.2, 3.56, 4.1, 0.85, note, size=10.5, colour=TEXT2)

    card(slide, 0.4, 4.66, 9.2, 0.54, fill=MARK)
    text(slide, 0.62, 4.66, 8.8, 0.54,
         [[("Next, by 20 December: ", True),
           ("the full set of configuration switches, and which host system calls gVisor really makes.",
            False)]], size=12, anchor=MSO_ANCHOR.MIDDLE)


NOTES = [
    "我負責量 gVisor 的效能代價。最常被引用的數字來自 2019 年的論文，之後 gVisor 換了預設的 platform，"
    "也改了存取檔案的方式，所以我們在現在的版本上重量。比較四個 runtime，差別在 system call 由誰處理："
    "runc 交給 host kernel，gVisor 交給使用者空間的 Sentry，Kata 交給 VM 裡的 guest kernel。",

    "這張表是各 runtime 相對於 runc 的成本倍數，越紅越慢。第一列是純運算，四個 runtime 一樣快，"
    "因為運算不經過 Sentry。往下看，只要做 system call 或 I/O，gVisor 就要付出代價："
    "一次 system call 是 5 到 10 倍，nginx 的吞吐量只剩 runc 的一到兩成。"
    "最後兩列是 gVisor 的優勢：啟動時間和 runc 一樣，記憶體只多 44 MiB；Kata 要開一台 VM，"
    "啟動要 3 秒多，記憶體要 249 MiB。這些都是在 WSL2 裡量的，gVisor KVM 和 Kata 是巢狀虛擬化。",

    "接著找代價的來源，方法是把 gVisor 的功能關掉再量一次。左邊是 system call："
    "systrap 會把程式裡固定的一段指令改寫成直接跳進 Sentry，所以預設大約是 runc 的 10 倍；"
    "把改寫關掉就變成 25 倍。右邊是開檔：預設是 5.8 倍，把 directfs 關掉變成 109 倍，"
    "2019 年的論文量到的是 216 倍。所以這兩項改進確實有效。"
    "之後會把其他設定也逐一對照，並統計 gVisor 實際對 host 發出哪些 system call。",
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

    cost_table(OUT / "cost_table.png", values, units)
    # runc and gVisor as shipped are the round-1 medians, the same numbers as in the table.
    # The switched-off runs are from the ablation probe (3 runs of 2 s each); its own
    # as-shipped runs agree with round 1 to within 2%.
    gvisor = COLOUR["runsc"]
    switch_chart(OUT / "syscall_patching.png", [
        ("runc", COLOUR["runc"], values["syscall_getppid"]["runc"]),
        ("gVisor, as shipped", gvisor, values["syscall_getppid"]["runsc"]),
        ("gVisor, patching off", tint(gvisor), probe[("runsc-nopatch", "syscall_getppid")]),
    ])
    switch_chart(OUT / "directfs.png", [
        ("runc", COLOUR["runc"], values["files_openclose_bind"]["runc"]),
        ("gVisor, as shipped", gvisor, values["files_openclose_bind"]["runsc"]),
        ("gVisor, directfs off", tint(gvisor), probe[("runsc-nodirectfs", "files_openclose_bind")]),
    ])

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(10), Inches(5.625)
    slide_setup(deck)
    slide_overview(deck)
    slide_mechanisms(deck)
    deck.save(OUT / "benchmark-slides.pptx")
    print(f"wrote 3 charts and benchmark-slides.pptx to {OUT}")


if __name__ == "__main__":
    main()
