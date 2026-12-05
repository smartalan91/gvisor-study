#!/usr/bin/env python3
"""Paired runtime-by-reuse experiment against the existing round-one image."""
import argparse
import hashlib
import json
import os
import platform
import random
import select
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from experiment import IMAGE, LIMITS, ROOT, cli
from experiment import DOCKER

RUNTIMES = ("runc", "runsc")
MODES = ("new-container", "reuse-container", "reuse-python")
CALLS = 10
ROUND_ONE = ROOT / "results/2026-12-06-round1"
REVENUE = {"0": 0, "1": 0, "2": 0, "3": 0}
for row in range(100_000):
    REVENUE[str(row % 4)] += (1 + row % 7) * (100 + row % 900)
EXPECTED = {"rows": 100_000, "revenue_cents_by_region": REVENUE}


class Worker:
    def __init__(self, runtime, mode, name, image, script, errors):
        self.name = name
        worker_mode = "resident" if mode == "reuse-python" else "child"
        self.process = subprocess.Popen(
            DOCKER + [
                "run", "--rm", "-i", "--pull=never", "--name", name,
                "--label", "study=ai-llm-session", "--runtime", runtime,
                *LIMITS, "--network", "none",
                "--mount", f"type=bind,src={script},dst=/session_worker.py,readonly",
                "--entrypoint", "python", image, "/session_worker.py", worker_mode,
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
        )
        self.pending = bytearray()

    def __enter__(self):
        return self

    def call(self, request):
        self.process.stdin.write(f"{request}\n".encode())
        self.process.stdin.flush()
        deadline = time.monotonic() + 60
        while b"\n" not in self.pending:
            if not select.select([self.process.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
                raise TimeoutError(f"{self.name}: no answer for request {request}")
            block = os.read(self.process.stdout.fileno(), 4096)
            if not block:
                raise RuntimeError(f"{self.name}: output closed before request {request}")
            self.pending.extend(block)
            if len(self.pending) > 65536:
                raise RuntimeError(f"{self.name}: unexpected output size")
        answer, _, rest = self.pending.partition(b"\n")
        self.pending = rest
        result = json.loads(answer)
        if result["request"] != request or not result["correct"] or result["csv_answer"] != EXPECTED:
            raise ValueError(f"{self.name}: incorrect result for request {request}: {result}")
        return result

    def __exit__(self, kind, value, trace):
        completed = False
        try:
            if kind is None:
                self.process.stdin.close()
                if self.process.wait(timeout=30):
                    raise RuntimeError(f"{self.name}: Docker exited with {self.process.returncode}")
                completed = True
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=10)
            self.process.stdin.close()
            self.process.stdout.close()
            if not completed:
                cli("rm", "-f", self.name, check=False)


def session(output, prefix, script, image, runtime, mode, round_number, position, count):
    session_name = f"{prefix}-{round_number}-{position}"
    responses = []
    errors_path = output / "stderr" / f"{session_name}.log"
    with errors_path.open("wb") as errors:
        start = time.perf_counter()

        def record(worker, request):
            sent = time.perf_counter()
            result = worker.call(request)
            received = time.perf_counter()
            responses.append({
                **result, "request_s": received - sent,
                "response_since_session_start_s": received - start,
            })

        if mode == "new-container":
            for request in range(1, count + 1):
                with Worker(runtime, mode, f"{session_name}-{request}", image, script, errors) as worker:
                    record(worker, request)
        else:
            with Worker(runtime, mode, session_name, image, script, errors) as worker:
                for request in range(1, count + 1):
                    record(worker, request)
        total = time.perf_counter() - start
    if not errors_path.stat().st_size:
        errors_path.unlink()
    return {
        "round": round_number, "position": position, "warmup": round_number == 0,
        "runtime": runtime, "mode": mode, "session_total_s": total, "calls": responses,
    }


def run(output, blocks):
    output.mkdir(parents=True, exist_ok=False)
    (output / "stderr").mkdir()
    reference = json.loads((ROUND_ONE / "meta.json").read_text())
    image = cli("image", "inspect", IMAGE, "--format", "{{.Id}}").stdout.strip()
    if image != reference["image"]["Id"]:
        raise RuntimeError(f"Round-one image mismatch: {image}")
    if "Seccomp_filters:\t0" not in Path("/proc/self/status").read_text().splitlines():
        raise RuntimeError("This WSL process still inherits a seccomp filter")
    order = [(runtime, mode) for runtime in RUNTIMES for mode in MODES]
    random.Random(20261206).shuffle(order)
    prefix = "ail-session-" + uuid.uuid4().hex[:8]
    paths = (Path(__file__), Path(__file__).with_name("session_worker.py"),
             Path(__file__).with_name("experiment.py"), ROOT / "image/workload.py")
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "kernel": platform.release(), "image": image, "session_calls": CALLS,
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True).strip(),
        "docker_version": json.loads(cli("version", "--format", "{{json .}}").stdout),
        "source_commit": subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.parent}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True).strip(),
        "runtime_order_seed": 20261206, "base_order": order, "blocks": blocks,
        "container_limits": LIMITS, "container_network": "none",
        "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in paths},
    }
    (output / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    with tempfile.TemporaryDirectory(prefix="ail-worker-") as directory:
        # A single read-only Linux filesystem copy serves all conditions.
        script = Path(directory) / "session_worker.py"
        shutil.copyfile(paths[1], script)
        script.chmod(0o444)
        Path(directory).chmod(0o755)
        with (output / "sessions.jsonl").open("w") as records:
            for block in range(blocks + 1):
                # Each condition appears in every position once per six blocks.
                offset = (block - 1) % len(order) if block else 0
                direction = order if block <= len(order) else list(reversed(order))
                block_order = direction[offset:] + direction[:offset]
                count = CALLS if block else 2
                for position, (runtime, mode) in enumerate(block_order, start=1):
                    result = session(output, prefix, script, image, runtime, mode,
                                     block, position, count)
                    records.write(json.dumps(result) + "\n")
                    records.flush()
                print(f"Round {block}/{blocks}: all six conditions passed", flush=True)
    if cli("ps", "-aq", "--filter", f"name={prefix}").stdout.strip():
        raise RuntimeError("Experiment containers remain after completion")
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(),
        "formal_sessions": blocks * len(order), "formal_calls": blocks * len(order) * CALLS,
        "no_residual_containers": True,
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blocks", type=int, choices=(6, 12), default=6)
    args = parser.parse_args()
    run(args.out.resolve(), args.blocks)
