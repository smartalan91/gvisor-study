#!/usr/bin/env python3
"""Live demo for the video: run the same test programs under each runtime, one row at a time.

    python3 demo.py compare    the four runtimes
    python3 demo.py switches   gVisor with one feature switched off at a time

Run as root inside the benchmark distro, in measurement mode (tools/wsl-net.ps1 none);
tools/demo.ps1 does this from Windows. Each test runs for about a second, so the numbers
wobble more than the medians under results/. They show the tool at work and are not for
quoting.
"""
import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path

IMAGE = "vt-bench:latest"
VOLUME = "/var/lib/vtbench/vol"  # host directory bind-mounted at /data
LIMITS = ["--cpus", "2", "--memory", "2g"]

# Test programs from image/src. Each prints one JSON object per result.
TESTS = {  # column key: (shell command, JSON "bench" value, field, unit)
    "compute": ("cpu_bench 20", "cpu_matmul", "seconds", "s"),
    "syscall": ("syscall_bench 1", "syscall_getppid", "ns_per_call", "ns"),
    "hostfile": ("files_bench openclose /data/testfile bind 1", "files_openclose_bind", "ns_per_op", "ns"),
}
HEADINGS = {"compute": "pure compute", "syscall": "one system call", "hostfile": "open a host file"}

# The colours of the figures: runc blue, gVisor systrap teal, gVisor KVM orange, Kata purple.
BLUE, TEAL, ORANGE, PURPLE, GREY = "#257de0", "#00b894", "#f47230", "#6a4ce2", "#8a8a8a"

SCENES = {
    "compare": {
        "title": "Same image, same test programs, four runtimes",
        "columns": ["compute", "syscall", "hostfile"],
        "rows": [  # Docker runtime, label, colour; the first row is the baseline
            ("runc", "runc", BLUE),
            ("runsc", "gVisor systrap", TEAL),
            ("runsc-kvm", "gVisor KVM", ORANGE),
            ("kata", "Kata Containers", PURPLE),
        ],
    },
    "switches": {
        "title": "gVisor systrap with one feature switched off",
        "columns": ["syscall", "hostfile"],
        "rows": [
            ("runsc", "default", TEAL),
            ("runsc-nopatch", "syscall patching off", GREY),
            ("runsc-nodirectfs", "directfs off", GREY),
        ],
    },
}

LABEL_WIDTH, VALUE_WIDTH, FACTOR_WIDTH = 24, 13, 7


def paint(text, colour=None, bold=False, dim=False, enabled=True):
    if not enabled:
        return text
    codes = []
    if bold:
        codes.append("1")
    if dim:
        codes.append("2")
    if colour:
        codes.append("38;2;{};{};{}".format(*(int(colour[i:i + 2], 16) for i in (1, 3, 5))))
    return f"\033[{';'.join(codes)}m{text}\033[0m" if codes else text


def amount(value, unit):
    """Three significant digits at most, in a unit a viewer can read at a glance."""
    if unit == "ns":
        for limit, scale, name in ((1e3, 1, "ns"), (1e6, 1e3, "µs"), (1e9, 1e6, "ms")):
            if value < limit:
                value, unit = value / scale, name
                break
    digits = 0 if value >= 100 else 1 if value >= 10 else 2
    return f"{value:.{digits}f} {unit}"


def factor(value, base):
    ratio = value / base
    if ratio >= 9.95:
        return f"{ratio:.0f}×"
    return f"{ratio:.1f}×" if ratio >= 0.95 else f"{ratio:.2f}×"


def docker_command(runtime, columns):
    script = " && ".join(TESTS[column][0] for column in columns)
    return (["docker", "run", "--rm", f"--runtime={runtime}"] + LIMITS
            + ["-v", f"{VOLUME}:/data", IMAGE, "sh", "-c", script])


def measure(runtime, columns):
    """Run the tests in one container; return {column: value}."""
    proc = subprocess.run(docker_command(runtime, columns), capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines()
        raise RuntimeError(lines[-1] if lines else f"exit code {proc.returncode}")
    found = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            record = json.loads(line)
            found[record.get("bench")] = record
    return {column: found[TESTS[column][1]][TESTS[column][2]] for column in columns}


def check_environment(runtimes):
    for line in Path("/proc/1/status").read_text().splitlines():
        if line.startswith("Seccomp_filters:") and int(line.split()[1]):
            sys.exit("PID 1 carries a seccomp filter: WSL is not in measurement mode, and gVisor's "
                     "systrap cannot start. Run tools/wsl-net.ps1 none first.")
    info = subprocess.run(["docker", "info", "--format", "{{json .Runtimes}}"],
                          capture_output=True, text=True, timeout=60)
    if info.returncode != 0:
        sys.exit(f"docker is not available: {info.stderr.strip()}")
    missing = [runtime for runtime in runtimes if runtime not in json.loads(info.stdout)]
    if missing:
        sys.exit(f"runtimes not registered with Docker: {', '.join(missing)} "
                 "(see setup/04_ablation_runtimes.sh)")
    if not (Path(VOLUME) / "testfile").exists():
        sys.exit(f"{VOLUME}/testfile is missing; run run/build_image.sh first")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("scene", choices=SCENES)
    parser.add_argument("--no-colour", action="store_true", help="plain text, no ANSI colours")
    parser.add_argument("--no-warmup", action="store_true",
                        help="skip the unshown first container of each runtime")
    args = parser.parse_args()
    scene = SCENES[args.scene]
    columns = scene["columns"]
    colour = not args.no_colour
    check_environment([runtime for runtime, _, _ in scene["rows"]])

    cell = VALUE_WIDTH + FACTOR_WIDTH
    print()
    print(paint(scene["title"], bold=True, enabled=colour))
    shown = docker_command("<runtime>", columns)  # on two lines, so that it fits in a large font
    print(paint("$ " + " ".join(shown[:-3]) + " \\", dim=True, enabled=colour))
    print(paint("      " + " ".join(shown[-3:-1]) + " " + shlex.quote(shown[-1]), dim=True, enabled=colour))
    print(flush=True)

    # The title and the command stay on screen while one unshown container per runtime
    # runs, so first-use costs (image unpacking) do not land on a shown row.
    if not args.no_warmup:
        for runtime, _, _ in scene["rows"]:
            subprocess.run(["docker", "run", "--rm", f"--runtime={runtime}", IMAGE, "true"],
                           capture_output=True, timeout=180)

    print(" " * LABEL_WIDTH + "".join(f"{HEADINGS[column]:>{cell}}" for column in columns))

    base = None
    for runtime, label, hue in scene["rows"]:
        print(paint(f"{label:<{LABEL_WIDTH}}", hue, bold=True, enabled=colour), end="", flush=True)
        try:
            values = measure(runtime, columns)
        except (RuntimeError, KeyError, subprocess.TimeoutExpired) as error:
            print(f"  failed: {error}")
            continue
        cells = []
        for column in columns:
            unit = TESTS[column][3]
            text = f"{amount(values[column], unit):>{VALUE_WIDTH}}"
            if base is None:
                text += " " * FACTOR_WIDTH
            else:
                text += paint(f"{factor(values[column], base[column]):>{FACTOR_WIDTH}}", hue, enabled=colour)
            cells.append(text)
        print("".join(cells), flush=True)
        if base is None:
            base = values
    print()
    print(paint(f"× = compared with the first row ({scene['rows'][0][1]}). "
                "Short runs; the measured medians are in benchmark/results/.", dim=True, enabled=colour))


if __name__ == "__main__":
    main()
