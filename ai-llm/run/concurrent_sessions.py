#!/usr/bin/env python3
"""Measure idle PSS and synchronized tool bursts across independent sandboxes."""
import argparse
import hashlib
import json
import platform
import random
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path

from experiment import IMAGE, LIMITS, ROOT, cli
from idle_tradeoff import BENCH, GAP, load_process_table, pss_snapshot
from session_reuse import ROUND_ONE, Worker

RUNTIME = "runsc"
SIZES = (1, 4, 8)
POLICIES = ("reuse-container", "reuse-python")
CONDITIONS = [(size, policy) for size in SIZES for policy in POLICIES]
PSS_AT = 3.0
SEED = 20261206


def burst(workers, request):
    release = None

    def mark_release():
        nonlocal release
        release = time.perf_counter()

    barrier = threading.Barrier(len(workers), action=mark_release, timeout=30)

    def invoke(worker):
        barrier.wait()
        started = time.perf_counter()
        try:
            outcome = {"answer": worker.call(request)}
        except Exception as error:
            outcome = {"error": f"{type(error).__name__}: {error}"}
        return {"start_offset_s": started - release,
                "response_s": time.perf_counter() - release, **outcome}

    with ThreadPoolExecutor(max_workers=len(workers)) as executor:
        jobs = [executor.submit(invoke, worker) for worker in workers]
        replies = [job.result() for job in jobs]
    return release, replies


def wait_for_containers(workers):
    names = [worker.name for worker in workers]
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        result = cli("inspect", "--format", "{{.Name}} {{.Id}} {{.State.Pid}}",
                     *names, check=False)
        found = {}
        for line in result.stdout.splitlines():
            name, container_id, pid = line.split()
            if int(pid) > 0:
                found[name.removeprefix("/")] = (container_id, int(pid))
        if set(found) == set(names):
            return [found[name] for name in names]
        if any(worker.process.poll() is not None for worker in workers):
            raise RuntimeError("A Docker client exited before all containers were ready")
        time.sleep(0.1)
    raise TimeoutError("Could not identify all containers before the first burst")


def workload(name, output, sessions, policy, script, image, process_table):
    record = {}
    with ExitStack() as stack:
        workers = []
        logs = []
        for index in range(sessions):
            container = f"{name}-{index + 1}"
            log = output / "stderr" / f"{container}.log"
            errors = stack.enter_context(log.open("wb"))
            logs.append(log)
            workers.append(stack.enter_context(Worker(RUNTIME, policy, container, image, script, errors)))

        identities = wait_for_containers(workers)
        if len(set(identities)) != sessions:
            raise RuntimeError("Container identities must be distinct")
        first_release, first = burst(workers, 1)
        if any("error" in reply for reply in first):
            raise RuntimeError(f"Could not prepare all sessions: {first}")
        idle_start = first_release + max(reply["response_s"] for reply in first)
        time.sleep(max(0, idle_start + PSS_AT - time.perf_counter()))
        sample_start = time.perf_counter() - idle_start
        table = process_table()
        trees = [pss_snapshot(identity, lambda: table) for identity in identities]
        pids = [proc["pid"] for tree in trees for proc in tree]
        sample_end = time.perf_counter() - idle_start
        if len(pids) != len(set(pids)) or not PSS_AT <= sample_start <= PSS_AT + 0.5 or sample_end >= GAP:
            raise RuntimeError(f"Invalid PSS snapshot coverage or timing: {sample_start:.4f}–{sample_end:.4f}s")
        time.sleep(max(0, idle_start + GAP - time.perf_counter()))
        second_release, second = burst(workers, 2)
        idle = second_release - idle_start
        record = {
            "container_ids": [identity[0] for identity in identities],
            "first": first, "second": second, "actual_gap_s": idle,
            "pss_sample_start_s": sample_start, "pss_sample_end_s": sample_end,
            "pss_trees": trees, "total_pss_kib": sum(proc["pss_kib"] for tree in trees for proc in tree),
        }
        if not GAP <= idle <= GAP + 0.5 or any("error" in reply for reply in second):
            # Preserve the batch, then make Worker abort and remove any failed containers.
            (output / f"{name}-failed-batch.json").write_text(json.dumps(record, indent=2) + "\n")
            raise RuntimeError(f"Invalid second burst for {name}; see its failed-batch log")
    for log in logs:
        if not log.stat().st_size:
            log.unlink()
    return record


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
                   ("experiment.py", "session_reuse.py", "session_worker.py", "idle_tradeoff.py"))
    order = list(CONDITIONS)
    random.Random(SEED).shuffle(order)
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "kernel": platform.release(),
        "image": image, "runtime": RUNTIME, "runtime_args": runtime_args, "gap_s": GAP,
        "pss_at_s": PSS_AT, "blocks": blocks, "seed": SEED, "base_order": order,
        "container_network": "none", "limits_per_container": LIMITS,
        "linux_cpus": info["NCPU"], "linux_memory_bytes": info["MemTotal"],
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True).strip(),
        "docker_version": info["ServerVersion"],
        "source_commit": subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.parent}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True).strip(),
        "source_sha256": {str(path.relative_to(ROOT.parent)): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in sources},
    }
    (output / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    prefix = "ail-burst-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix="ail-burst-worker-") as directory:
        script = Path(directory) / "session_worker.py"
        shutil.copyfile(ROOT / "run/session_worker.py", script)
        script.chmod(0o444)
        Path(directory).chmod(0o755)
        with (output / "batches.jsonl").open("w") as records:
            for block in range(blocks + 1):
                offset = (block - 1) % len(order) if block else 0
                direction = order if block <= len(order) else list(reversed(order))
                for position, (sessions, policy) in enumerate(direction[offset:] + direction[:offset], 1):
                    result = workload(f"{prefix}-{block}-{position}", output, sessions, policy,
                                      script, image, process_table)
                    entry = {"block": block, "position": position, "sessions": sessions,
                             "policy": policy, **result}
                    records.write(json.dumps(entry) + "\n")
                    records.flush()
                print(f"Round {block}/{blocks}: all six batches passed", flush=True)
    if cli("ps", "-aq", "--filter", f"name={prefix}").stdout.strip():
        raise RuntimeError("Experiment containers remain")
    formal_bursts = blocks * len(CONDITIONS)
    formal_requests = blocks * sum(sessions for sessions, _ in CONDITIONS)
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(), "formal_bursts": formal_bursts,
        "formal_next_requests": formal_requests, "formal_correct_next_requests": formal_requests,
        "no_residual": True,
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blocks", type=int, choices=(6, 12), default=6)
    args = parser.parse_args()
    run(args.out.resolve(), args.blocks)
