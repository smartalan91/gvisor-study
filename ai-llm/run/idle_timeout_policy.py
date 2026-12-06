#!/usr/bin/env python3
"""Replay short and long gaps with three Python-worker retention policies."""
import argparse
import hashlib
import json
import platform
import random
import shutil
import subprocess
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from concurrent_sessions import RUNTIME, burst, wait_for_containers
from experiment import IMAGE, LIMITS, ROOT, cli
from idle_tradeoff import BENCH, load_process_table, pss_snapshot
from session_reuse import ROUND_ONE, Worker

SESSIONS = 4
GAPS = (2, 8)
TTL = 4
POLICIES = ("keep", "timeout", "release")
CONDITIONS = [(gap, policy) for gap in GAPS for policy in POLICIES]
SAMPLES = {2: (1.25,), 8: (1.25, 6.25)}
SEED = 20261206


def batch(name, output, gap, policy, image, script, process_table):
    logs = []
    with ExitStack() as stack:
        def start_workers(generation):
            workers, lifetimes = [], []
            for i in range(SESSIONS):
                container = f"{name}-{generation}-{i}"
                path = output / "stderr" / f"{container}.log"
                logs.append(path)
                errors = stack.enter_context(path.open("wb"))
                life = stack.enter_context(ExitStack())
                lifetimes.append(life)
                workers.append(life.enter_context(
                    Worker(RUNTIME, "reuse-python", container, image, script, errors)))
            return workers, lifetimes

        warm, lifetimes = start_workers("first")
        identities = wait_for_containers(warm)
        started, first = burst(warm, 1)
        idle_start = started + max(answer["response_s"] for answer in first)
        if any("error" in answer for answer in first):
            raise RuntimeError(f"Could not warm workers: {first}")
        release_at = {"keep": None, "timeout": TTL if gap > TTL else None, "release": 0}[policy]
        samples = list(SAMPLES[gap])
        if release_at is not None:
            samples.append(release_at)
        released = None
        snapshots = []
        for target in sorted(samples):
            time.sleep(max(0, idle_start + target - time.perf_counter()))
            elapsed = time.perf_counter() - idle_start
            if target == release_at:
                with ThreadPoolExecutor(max_workers=SESSIONS) as executor:
                    list(executor.map(lambda life: life.close(), lifetimes))
                released = {"trigger_s": elapsed, "removed_s": time.perf_counter() - idle_start}
                continue
            table = process_table()
            if released is None:
                trees = [pss_snapshot(identity, lambda: table) for identity in identities]
            else:
                ids = {identity[0] for identity in identities}
                if any(comm.startswith("containerd-shim") and ids.intersection(cmd.split())
                       for _, comm, cmd in table.values()):
                    raise RuntimeError("Expected all released workers to be removed")
                trees = []
            members = [proc for tree in trees for proc in tree]
            end = time.perf_counter() - idle_start
            if len({p["pid"] for p in members}) != len(members) or not target <= elapsed <= target + 0.6 or end >= gap:
                raise RuntimeError(f"Invalid PSS sample at {elapsed:.3f}–{end:.3f} s (target {target})")
            snapshots.append({"target_s": target, "start_s": elapsed, "end_s": end,
                              "trees": trees, "pss_kib": sum(p["pss_kib"] for p in members)})
        time.sleep(max(0, idle_start + gap - time.perf_counter()))
        arrival = time.perf_counter()
        next_workers = warm if released is None else start_workers("second")[0]
        dispatched, second = burst(next_workers, 2)
        gap_actual = arrival - idle_start
        result = {"actual_gap_s": gap_actual, "release": released, "samples": snapshots, "first": first,
                  "second": second, "batch_reply_s": dispatched - arrival + max(r["response_s"] for r in second),
                  "next_launch_and_dispatch_s": dispatched - arrival}
        if not gap <= gap_actual <= gap + 0.6 or any("error" in reply for reply in second):
            (output / f"{name}-failed.json").write_text(json.dumps(result, indent=2) + "\n")
            raise RuntimeError("Second wave failed or missed its arrival window")
    for log in logs:
        if not log.stat().st_size:
            log.unlink()
    return result


def run(output, blocks):
    output.mkdir(parents=True, exist_ok=False)
    (output / "stderr").mkdir()
    reference = json.loads((ROUND_ONE / "meta.json").read_text())
    image = cli("image", "inspect", IMAGE, "--format", "{{.Id}}").stdout.strip()
    if image != reference["image"]["Id"]:
        raise RuntimeError(f"Round-one image mismatch: {image}")
    if "Seccomp_filters:\t0" not in Path("/proc/self/status").read_text().splitlines():
        raise RuntimeError("This WSL process still inherits a seccomp filter")
    process_table = load_process_table()
    info = json.loads(cli("info", "--format", "{{json .}}").stdout)
    runtime_args = info["Runtimes"][RUNTIME]["runtimeArgs"]
    if "--platform=systrap" not in runtime_args:
        raise RuntimeError(f"Expected systrap, saw {runtime_args}")
    sources = [Path(__file__), ROOT / "image/workload.py", BENCH]
    sources.extend(ROOT / "run" / name for name in
                   ("experiment.py", "session_reuse.py", "session_worker.py", "idle_tradeoff.py",
                    "concurrent_sessions.py"))
    order = list(CONDITIONS)
    random.Random(SEED).shuffle(order)
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "kernel": platform.release(),
        "image": image, "runtime": RUNTIME, "runtime_args": runtime_args,
        "gaps_s": GAPS, "ttl_s": TTL, "sessions": SESSIONS, "blocks": blocks,
        "samples_s": SAMPLES, "seed": SEED, "base_order": order, "limits_per_container": LIMITS,
        "docker_version": info["ServerVersion"], "linux_cpus": info["NCPU"],
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True).strip(),
        "source_commit": subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.parent}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True).strip(),
        "source_sha256": {str(p.relative_to(ROOT.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sources},
    }
    (output / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    prefix = "ail-ttl-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix="ail-ttl-worker-") as directory:
        script = Path(directory) / "session_worker.py"
        shutil.copyfile(ROOT / "run/session_worker.py", script)
        script.chmod(0o444)
        Path(directory).chmod(0o755)
        with (output / "batches.jsonl").open("w") as records:
            for block in range(blocks + 1):
                offset = (block - 1) % len(order) if block else 0
                direction = order if block <= len(order) else list(reversed(order))
                for position, (gap, policy) in enumerate(direction[offset:] + direction[:offset], 1):
                    result = batch(f"{prefix}-{block}-{position}", output, gap, policy,
                                   image, script, process_table)
                    entry = {"block": block, "position": position, "gap_s": gap, "policy": policy, **result}
                    records.write(json.dumps(entry) + "\n")
                    records.flush()
                print(f"Round {block}/{blocks}: all six batches passed", flush=True)
    if cli("ps", "-aq", "--filter", f"name={prefix}").stdout.strip():
        raise RuntimeError("Experiment containers remain")
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(), "formal_batches": blocks * len(order),
        "formal_answers": 2 * blocks * len(order) * SESSIONS, "no_residual": True,
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blocks", type=int, choices=(6, 12), default=6)
    args = parser.parse_args()
    run(args.out.resolve(), args.blocks)
