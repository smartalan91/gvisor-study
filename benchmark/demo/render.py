#!/usr/bin/env python3
"""Turn an asciicast file (see record.py) into a video: the recorded output at the recorded times.

    python render.py <file.cast> <file.mp4> [--ffmpeg PATH] [--hold SECONDS]

The video is a replay of what the command printed, drawn as text. It is not a capture of
a screen. Needs Pillow, a monospaced font and ffmpeg (on PATH, or given with --ffmpeg).

It understands what demo.py prints and nothing more of a terminal: text, line breaks,
and the codes for colour, bold and dim.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1920, 1080, 30
MARGIN_X, MARGIN_Y = 80, 72
BACKGROUND, FOREGROUND = (17, 20, 23), (216, 222, 230)
LINE_SPACING = 1.5   # line height, in font sizes
DIM = 0.55           # how much of its own colour dim text keeps; the rest is background

FONTS = [  # regular, bold
    ("C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/consolab.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"),
]

SGR = re.compile(r"\x1b\[([0-9;]*)m")
UNFINISHED = re.compile(r"\x1b(\[[0-9;]*)?$")
PLAIN = (None, False, False)  # colour, bold, dim


class Screen:
    """The lines a terminal of the given width would show."""

    def __init__(self, cols, rows):
        self.cols, self.rows = cols, rows
        self.lines = [[]]  # each line is a list of (character, style)
        self.col = 0
        self.style = PLAIN
        self.pending = ""  # an escape sequence cut in two by the end of an event

    def feed(self, text):
        text = self.pending + text
        cut = UNFINISHED.search(text)
        self.pending = text[cut.start():] if cut else ""
        if cut:
            text = text[:cut.start()]
        position = 0
        for code in SGR.finditer(text):
            self.write(text[position:code.start()])
            self.restyle(code.group(1))
            position = code.end()
        self.write(text[position:])

    def restyle(self, parameters):
        colour, bold, dim = self.style
        codes = [int(code) if code else 0 for code in parameters.split(";")]
        while codes:
            code = codes.pop(0)
            if code == 0:
                colour, bold, dim = PLAIN
            elif code == 1:
                bold = True
            elif code == 2:
                dim = True
            elif code == 22:
                bold = dim = False
            elif code == 39:
                colour = None
            elif code == 38 and codes[:1] == [2] and len(codes) >= 4:
                colour = tuple(codes[1:4])
                codes = codes[4:]
        self.style = (colour, bold, dim)

    def write(self, text):
        for character in text:
            if character == "\r":
                self.col = 0
            elif character == "\n":
                self.lines.append([])
            else:
                if self.col >= self.cols:  # wrap, as a terminal does
                    self.lines.append([])
                    self.col = 0
                line = self.lines[-1]
                line.extend([(" ", PLAIN)] * (self.col - len(line)))
                line[self.col:self.col + 1] = [(character, self.style)]
                self.col += 1

    def snapshot(self):
        return tuple(tuple(line) for line in self.lines[-self.rows:])


def load_fonts(cols):
    """The largest size at which `cols` characters fit between the margins."""
    for regular, bold in FONTS:
        if Path(regular).exists() and Path(bold).exists():
            break
    else:
        sys.exit("no monospaced font found; add one to FONTS in render.py")
    for size in range(72, 8, -1):
        font = ImageFont.truetype(regular, size)
        if font.getlength("M") * cols <= WIDTH - 2 * MARGIN_X:
            return font, ImageFont.truetype(bold, size), font.getlength("M"), round(size * LINE_SPACING)
    sys.exit(f"{cols} columns do not fit in {WIDTH} pixels")


def draw(lines, regular, bold, cell, line_height):
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    pen = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        for col, (character, (colour, is_bold, is_dim)) in enumerate(line):
            if character == " ":
                continue
            colour = colour or FOREGROUND
            if is_dim:
                colour = tuple(round(DIM * c + (1 - DIM) * b) for c, b in zip(colour, BACKGROUND))
            pen.text((round(MARGIN_X + col * cell), MARGIN_Y + row * line_height), character,
                     font=bold if is_bold else regular, fill=colour)
    return image


def find_ffmpeg(given):
    found = given or shutil.which("ffmpeg")
    if not found:
        try:
            import imageio_ffmpeg  # the Python package that ships an ffmpeg binary
            found = imageio_ffmpeg.get_ffmpeg_exe()
        except ImportError:
            sys.exit("ffmpeg not found: put it on PATH, pass --ffmpeg, or pip install imageio-ffmpeg")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cast", type=Path)
    parser.add_argument("video", type=Path)
    parser.add_argument("--ffmpeg", help="path of the ffmpeg program")
    parser.add_argument("--hold", type=float, default=3.0, help="seconds to stay on the last frame")
    args = parser.parse_args()
    ffmpeg = find_ffmpeg(args.ffmpeg)

    rows = [json.loads(line) for line in args.cast.read_text(encoding="utf-8").splitlines() if line.strip()]
    header, events = rows[0], [row for row in rows[1:] if row[1] == "o"]
    screen = Screen(header["width"], header["height"])
    regular, bold, cell, line_height = load_fonts(header["width"])

    # One picture per change of the screen, at the video frame in which the change happens.
    frames = [(0, screen.snapshot())]
    for seconds, _, text in events:
        screen.feed(text)
        number, shown = int(seconds * FPS), screen.snapshot()
        if shown == frames[-1][1]:
            continue
        if number <= frames[-1][0]:
            frames[-1] = (frames[-1][0], shown)
        else:
            frames.append((number, shown))

    length = (frames[-1][0] + round(args.hold * FPS)) / FPS
    with tempfile.TemporaryDirectory() as folder:
        listing = []
        for index, (number, shown) in enumerate(frames):
            picture = Path(folder) / f"{index:04d}.png"
            draw(shown, regular, bold, cell, line_height).save(picture)
            later = frames[index + 1][0] if index + 1 < len(frames) else number + round(args.hold * FPS)
            listing += [f"file '{picture.as_posix()}'", f"duration {(later - number) / FPS:.4f}"]
        listing.append(listing[-2])  # the concat reader needs the last file twice; -t cuts the extra
        (Path(folder) / "frames.txt").write_text("\n".join(listing) + "\n", encoding="utf-8")
        subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                        "-i", str(Path(folder) / "frames.txt"), "-vf", f"fps={FPS},format=yuv420p",
                        "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "slow", "-crf", "16",
                        "-movflags", "+faststart", str(args.video)], check=True)
    print(f"wrote {args.video}: {length:.1f} s, {len(frames)} different pictures, {WIDTH}x{HEIGHT}")


if __name__ == "__main__":
    main()
