#!/usr/bin/env python3
"""Run a command and save what it prints, with the time of each piece, as an asciicast file.

    python3 record.py <file.cast> [--cols N] [--rows N] -- <command> [argument ...]

The output is also passed through to the terminal. The file is asciicast v2 (one JSON
value per line): asciinema can play it, and render.py turns it into a video.
"""
import argparse
import codecs
import json
import subprocess
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("cast", help="file to write")
    parser.add_argument("--cols", type=int, default=110, help="width of the terminal to replay in")
    parser.add_argument("--rows", type=int, default=22, help="height of the terminal to replay in")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="-- followed by the command to run")
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("no command given")

    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    with open(args.cast, "w", encoding="utf-8", newline="\n") as cast:
        header = {"version": 2, "width": args.cols, "height": args.rows,
                  "timestamp": int(time.time()), "title": " ".join(command)}
        cast.write(json.dumps(header, ensure_ascii=False) + "\n")
        start = time.monotonic()
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
        while True:
            chunk = proc.stdout.read(4096)  # returns as soon as anything is available
            if not chunk:
                break
            text = decoder.decode(chunk)
            if not text:
                continue
            elapsed = round(time.monotonic() - start, 3)
            # A terminal needs a carriage return with each line feed; a pipe does not carry one.
            shown = text.replace("\r\n", "\n").replace("\n", "\r\n")
            cast.write(json.dumps([elapsed, "o", shown], ensure_ascii=False) + "\n")
            cast.flush()
            sys.stdout.write(text)
            sys.stdout.flush()
        return proc.wait()


if __name__ == "__main__":
    sys.exit(main())
