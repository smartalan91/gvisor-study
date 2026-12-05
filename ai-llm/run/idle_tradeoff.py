#!/usr/bin/env python3
"""Measure Ubuntu host process PSS and the next response after a 5 s idle gap."""
import argparse
import hashlib
import importlib.util
import json
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from experiment import IMAGE, LIMITS, ROOT, cli
from session_reuse import MODES, ROUND_ONE, RUNTIMES, Worker

GAP = 5.0
SNAPSHOTS = (1.0, 4.0)
BENCH = ROOT.parent / "benchmark/run/bench.py"
SEED = 20261207


def load_process_table():
    """Reuse benchmark's process inventory without writing into its directory."""
    spec = importlib.util.spec_from_file_location("group_bench", BENCH)
    bench = importlib.util.module_from_spec(spec)
    original = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(bench)
    finally:
        sys.dont_write_bytecode = original
    return bench.process_table


def membership(name):
    container_id, pid = cli("inspect", "--format", "{{.Id}} {{.State.Pid}}", name).stdout.split()
    return container_id, int(pid)


def pss_snapshot(identity, process_table):
    container_id, init_pid = identity
    table = process_table()
    shims = [pid for pid, (_, comm, command) in table.items()
             if comm.startswith("containerd-shim") and container_id in command.split()]
    if len(shims) != 1:
        raise RuntimeError(f"Expected one shim for {container_id}, found {shims}")
    members = set(shims)
    frontier = set(shims)
    while frontier:
        frontier = {pid for pid, (ppid, _, _) in table.items()
                    if ppid in frontier and pid not in members}
        members.update(frontier)
    if init_pid not in members:
        raise RuntimeError(f"Container init PID {init_pid} is outside its shim tree")
    processes = []
    for pid in sorted(members):
        lines = Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()
        pss = next((int(line.split()[1]) for line in lines if line.startswith("Pss:")), None)
        if pss is None or pss <= 0:
            raise RuntimeError(f"Missing PSS for PID {pid}")
        processes.append({"pid": pid, "comm": table[pid][1], "pss_kib": pss})
    return processes


def assert_removed(name, identity, process_table):
    if cli("ps", "-aq", "--filter", f"name=^/{name}$").stdout.strip():
        raise RuntimeError(f"Released container {name} is still present")
    container_id, _ = identity
    if any(comm.startswith("containerd-shim") and container_id in command.split()
           for _, comm, command in process_table().values()):
        raise RuntimeError(f"Released container {name} still has a shim")


def trial(runtime, mode, name, image, script, errors, process_table):
    snapshots = []

    def wait_and_sample(first_completed, worker_name, identity, released):
        for target in SNAPSHOTS:
            time.sleep(max(0, first_completed + target - time.perf_counter()))
            elapsed = time.perf_counter() - first_completed
            if released:
                assert_removed(worker_name, identity, process_table)
                members = []
            else:
                members = pss_snapshot(identity, process_table)
            finished = time.perf_counter() - first_completed
            if not target <= elapsed <= target + 0.5 or finished >= GAP:
                raise RuntimeError(f"Memory probe missed its idle window: {elapsed:.3f}–{finished:.3f}s")
            snapshots.append({
                "idle_s": elapsed, "sample_end_s": finished, "processes": members,
                "pss_kib": sum(member["pss_kib"] for member in members),
            })
        time.sleep(max(0, first_completed + GAP - time.perf_counter()))

    with Worker(runtime, mode, name, image, script, errors) as worker:
        first = worker.call(1)
        first_completed = time.perf_counter()
        identity = membership(worker.name)
        if mode != "new-container":
            wait_and_sample(first_completed, worker.name, identity, released=False)
            sent = time.perf_counter()
            second = worker.call(2)
            received = time.perf_counter()
    if mode == "new-container":
        wait_and_sample(first_completed, name, identity, released=True)
        sent = time.perf_counter()
        with Worker(runtime, mode, name + "-next", image, script, errors) as worker:
            second = worker.call(2)
            received = time.perf_counter()
    if not GAP <= sent - first_completed <= GAP + 0.5:
        raise RuntimeError(f"Second call missed its scheduled time: {sent - first_completed:.3f}s")
    return {"calls": [first, second], "snapshots": snapshots,
            "idle_before_request_s": sent - first_completed, "next_response_s": received - sent}


def run(output, blocks):
    output.mkdir(parents=True, exist_ok=False)
    (output / "stderr").mkdir()
    process_table = load_process_table()
    reference = json.loads((ROUND_ONE / "meta.json").read_text())
    image = cli("image", "inspect", IMAGE, "--format", "{{.Id}}").stdout.strip()
    if image != reference["image"]["Id"]:
        raise RuntimeError(f"Round-one image mismatch: {image}")
    if "Seccomp_filters:\t0" not in Path("/proc/self/status").read_text().splitlines():
        raise RuntimeError("This WSL process still inherits a seccomp filter")
    paths = (Path(__file__), Path(__file__).with_name("session_worker.py"),
             Path(__file__).with_name("session_reuse.py"), Path(__file__).with_name("experiment.py"),
             ROOT / "image/workload.py", BENCH)
    order = [(rt, mode) for rt in RUNTIMES for mode in MODES]
    random.Random(SEED).shuffle(order)
    prefix = "ail-idle-" + uuid.uuid4().hex[:8]
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "kernel": platform.release(),
        "image": image, "gap_s": GAP, "snapshot_targets_s": SNAPSHOTS, "blocks": blocks,
        "seed": SEED, "base_order": order, "container_network": "none", "limits": LIMITS,
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True).strip(),
        "docker_version": json.loads(cli("version", "--format", "{{json .}}").stdout),
        "source_commit": subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.parent}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True).strip(),
        "source_sha256": {str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in paths},
    }
    (output / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    with tempfile.TemporaryDirectory(prefix="ail-idle-worker-") as directory:
        script = Path(directory) / "session_worker.py"
        shutil.copyfile(paths[1], script)
        script.chmod(0o444)
        Path(directory).chmod(0o755)
        with (output / "trials.jsonl").open("w") as records:
            for block in range(blocks + 1):
                offset = (block - 1) % len(order) if block else 0
                direction = order if block <= len(order) else list(reversed(order))
                for position, (runtime, mode) in enumerate(direction[offset:] + direction[:offset], 1):
                    name = f"{prefix}-{block}-{position}"
                    log = output / "stderr" / (name + ".log")
                    with log.open("wb") as errors:
                        result = trial(runtime, mode, name, image, script, errors, process_table)
                    if not log.stat().st_size:
                        log.unlink()
                    records.write(json.dumps({"block": block, "position": position,
                                              "runtime": runtime, "mode": mode, **result}) + "\n")
                    records.flush()
                print(f"Round {block}/{blocks}: all six conditions passed", flush=True)
    if cli("ps", "-aq", "--filter", f"name={prefix}").stdout.strip():
        raise RuntimeError("Experiment containers remain")
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "formal_trials": blocks * len(order), "formal_answers": blocks * len(order) * 2,
        "formal_snapshots": blocks * len(order) * len(SNAPSHOTS), "no_residual": True,
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blocks", type=int, choices=(6, 12), default=6)
    args = parser.parse_args()
    run(args.out.resolve(), args.blocks)
