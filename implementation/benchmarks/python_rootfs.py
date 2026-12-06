#!/usr/bin/env python3
"""Compare read-only Directfs and EROFS root filesystems using the team workload."""

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import uuid


BACKENDS = ("directfs", "erofs")
MODES = ("startup", "import", "csv", "full")
PYTHON = "/usr/local/bin/python"
CHECK = """
import json, os, socket

with open("/proc/self/mountinfo") as stream:
    root = next(line for line in stream if line.split()[4] == "/")
mount, filesystem = root.split(" - ", 1)
try:
    with open("/rootfs-check/new-file", "x"):
        pass
except OSError as error:
    write_error = error.errno
else:
    write_error = None
print(json.dumps({
    "uid": os.getuid(),
    "gid": os.getgid(),
    "interfaces": sorted(name for _, name in socket.if_nameindex()),
    "read_only": "ro" in mount.split()[5].split(","),
    "filesystem": filesystem.split()[0],
    "write_errno": write_error,
}))
"""


def make_spec(rootfs, image, command):
    spec = {
        "ociVersion": "1.0.2",
        "process": {
            "terminal": False,
            "args": command,
            "cwd": "/app",
            "user": {"uid": 65534, "gid": 65534},
            "noNewPrivileges": True,
            "env": [
                "PATH=/usr/local/bin:/usr/bin:/bin",
                "LANG=C.UTF-8",
                "PYTHONDONTWRITEBYTECODE=1",
                "PYTHONUNBUFFERED=1",
                "OPENBLAS_NUM_THREADS=1",
                "OMP_NUM_THREADS=1",
                "MKL_NUM_THREADS=1",
            ],
        },
        "root": {"path": str(rootfs), "readonly": True},
        "mounts": [
            {"destination": "/proc", "type": "proc", "source": "proc",
             "options": ["nosuid", "noexec", "nodev"]},
            {"destination": "/dev", "type": "tmpfs", "source": "tmpfs",
             "options": ["nosuid", "mode=755", "size=16m"]},
        ],
        "linux": {"namespaces": [
            {"type": name} for name in ("pid", "ipc", "uts", "mount", "network")
        ]},
    }
    if image is not None:
        spec["annotations"] = {
            "dev.gvisor.spec.rootfs.type": "erofs",
            "dev.gvisor.spec.rootfs.source": str(image),
        }
    return spec


def run_sandbox(runtime, bundle, spec):
    (bundle / "config.json").write_text(json.dumps(spec))
    name = f"cs5412-python-{uuid.uuid4().hex}"
    start = time.perf_counter()
    try:
        result = subprocess.run(
            [*runtime, "run", "--bundle", str(bundle), name],
            check=True, capture_output=True, text=True, timeout=90,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        subprocess.run([*runtime, "delete", "--force", name],
                       capture_output=True, timeout=15)
        raise RuntimeError(f"runsc failed for {name}: {error.stderr}") from error
    return time.perf_counter() - start, json.loads(result.stdout)


def verify_boundary(backend, security):
    if (security["uid"] != 65534 or security["gid"] != 65534
            or set(security["interfaces"]) - {"lo"} or not security["read_only"]
            or security["write_errno"] != errno.EROFS
            or (security["filesystem"] == "erofs") != (backend == "erofs")):
        raise RuntimeError(f"unexpected sandbox configuration for {backend}: {security}")


def summarize(samples, modes):
    summary = {}
    for mode in modes:
        summary[mode] = {}
        for backend in BACKENDS:
            group = [sample for sample in samples
                     if sample["mode"] == mode and sample["backend"] == backend]
            fields = {"wall_s": [sample["wall_s"] for sample in group]}
            for phase in group[0]["phases"]:
                fields[phase] = [sample["phases"][phase] for sample in group]
            summary[mode][backend] = {
                field: {"n": len(values), "median": statistics.median(values),
                        "min": min(values), "max": max(values)}
                for field, values in fields.items()
            }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="trusted Docker export of the Python workload")
    parser.add_argument("output", type=Path, help="new output directory")
    parser.add_argument("--samples", type=int, default=24, help="per mode and filesystem")
    parser.add_argument("--mode", choices=MODES, help="run only the selected workload")
    parser.add_argument("--runsc", default="runsc")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    if os.geteuid() != 0:
        parser.error("run inside the dedicated Linux benchmark container as root")
    args.output.mkdir()
    with args.archive.open("rb") as archive:
        archive_hash = hashlib.file_digest(archive, "sha256").hexdigest()

    with tempfile.TemporaryDirectory(prefix="cs5412-python-rootfs-") as tmp:
        bundle = Path(tmp)
        rootfs = bundle / "rootfs"
        rootfs.mkdir()
        subprocess.run(["tar", "-xpf", args.archive, "-C", rootfs], check=True)
        check_dir = rootfs / "rootfs-check"
        check_dir.mkdir()
        check_dir.chmod(0o777)
        image = bundle / "rootfs.erofs"
        with (args.output / "mkfs.log").open("x") as log:
            subprocess.run(["mkfs.erofs", "-E", "noinline_data", image, rootfs],
                           check=True, stdout=log, stderr=subprocess.STDOUT)
        state = bundle / "runsc"
        runtime = [args.runsc, "--root", str(state), "--platform=systrap",
                   "--network=none", "--directfs=true", "--ignore-cgroups=true"]
        try:
            samples = compare(args, runtime, bundle, rootfs, image, archive_hash)
        finally:
            netns = state / "null-netns"
            if netns.is_mount():
                subprocess.run(["umount", netns], check=True)
    modes = (args.mode,) if args.mode else MODES
    (args.output / "summary.json").write_text(json.dumps(summarize(samples, modes), indent=2) + "\n")


def compare(args, runtime, bundle, rootfs, image, archive_hash):
    sources = {"directfs": None, "erofs": image}
    checks = {}
    for backend in BACKENDS:
        spec = make_spec(rootfs, sources[backend], [PYTHON, "-c", CHECK])
        _, checks[backend] = run_sandbox(runtime, bundle, spec)
        verify_boundary(backend, checks[backend])
    metadata = {
        "runtime": subprocess.check_output([args.runsc, "--version"], text=True).strip(),
        "host": list(os.uname()), "archive_sha256": archive_hash,
        "erofs_size_bytes": image.stat().st_size, "security_checks": checks,
        "samples_per_case": args.samples,
    }
    (args.output / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")

    samples = []
    with (args.output / "samples.jsonl").open("x") as records:
        for mode in (args.mode,) if args.mode else MODES:
            for index in range(-1, args.samples):
                order = BACKENDS if index % 2 == 0 else BACKENDS[::-1]
                for backend in order:
                    spec = make_spec(rootfs, sources[backend],
                                     [PYTHON, "/app/workload.py", mode])
                    try:
                        elapsed, result = run_sandbox(runtime, bundle, spec)
                    except RuntimeError as error:
                        raise RuntimeError(f"{mode}, {backend}, sample {index}: {error}") from error
                    if not result["correct"] or result["mode"] != mode:
                        raise RuntimeError(f"unexpected workload result: {result}")
                    if index < 0:
                        continue
                    sample = {**result, "backend": backend, "sample": index,
                              "wall_s": elapsed}
                    samples.append(sample)
                    records.write(json.dumps(sample, sort_keys=True) + "\n")
                    records.flush()
            print(f"completed {mode}", flush=True)
    return samples


if __name__ == "__main__":
    main()
