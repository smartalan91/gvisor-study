#!/usr/bin/env python3
"""Compare resident, lost, and explicitly persisted state across sandbox recovery."""
import argparse
import hashlib
import json
import os
import platform
import random
import shutil
import subprocess
import tempfile
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from experiment import IMAGE, LIMITS, ROOT, cli
from session_reuse import REVENUE, ROUND_ONE

TTL, GAP = 4, 8
POLICIES = ("keep", "lose-state", "save-state")
MODEL_BASE = Path("/var/lib/gvisor-ai-llm/local-model")
MODEL_NAME = "qwen2.5-0.5b-instruct-q4_k_m.gguf"
TOOLS = ("summarize_csv", "rank_regions")


@contextmanager
def sandbox(name, image, script, state_dir=None):
    mount = (["--tmpfs", "/state:rw,noexec,nosuid,uid=65534,gid=65534,mode=0700,size=1m"]
             if state_dir is None else
             ["--mount", f"type=bind,src={state_dir},dst=/state"])
    command = ["run", "-d", "--rm", "--pull=never", "--name", name, "--runtime", "runsc",
               "--label", "study=ai-llm-state", *LIMITS, "--network", "none",
               "--mount", f"type=bind,src={script},dst=/state_tools.py,readonly",
               *mount, "--entrypoint", "python", image, "-c", "import time; time.sleep(200)"]
    try:
        container_id = cli(*command).stdout.strip()
        yield container_id
    finally:
        cli("rm", "-f", name, check=False)
        if cli("ps", "-aq", "--filter", f"name=^/{name}$").stdout.strip():
            raise RuntimeError(f"Container still present after cleanup: {name}")


def ask_tool(name, tool, session, portfolio):
    if tool not in TOOLS:
        raise ValueError(f"Unsupported tool: {tool}")
    return json.loads(cli("exec", name, "python", "/state_tools.py", tool, session, str(portfolio)).stdout)


def expected_rank(portfolio):
    region = max(range(portfolio, 4, 2), key=lambda n: REVENUE[str(n)])
    return {"region": region, "revenue_cents": REVENUE[str(region)]}


def validate_rank(result, portfolio, digest):
    if result != {"status": "ok", **expected_rank(portfolio), "sha256": digest}:
        raise RuntimeError(f"Bad persisted report: {result}")


def directory(root, session, persist):
    if not persist:
        return None
    state_dir = root / session
    state_dir.mkdir(mode=0o700)
    os.chown(state_dir, 65534, 65534)
    return state_dir


def trial(root, prefix, image, script, policy):
    with ExitStack() as stack:
        lifetimes = []
        first = []
        for portfolio in range(2):
            name = f"{prefix}-{portfolio}"
            session = uuid.uuid4().hex
            state_dir = directory(root, session, policy == "save-state")
            life = stack.enter_context(ExitStack())
            container_id = life.enter_context(sandbox(name, image, script, state_dir))
            lifetimes.append(life)
            result = ask_tool(name, TOOLS[0], session, portfolio)
            if result["status"] != "saved":
                raise RuntimeError(f"Could not save session: {result}")
            if state_dir is not None:
                data = (state_dir / "summary.json").read_bytes()
                if len(data) != result["bytes"] or hashlib.sha256(data).hexdigest() != result["sha256"]:
                    raise RuntimeError("Host observed a different artifact")
            first.append({"name": name, "session": session, "id": container_id, "state": result})
        idle = time.perf_counter()
        removed_s = None
        if policy != "keep":
            time.sleep(max(0, idle + TTL - time.perf_counter()))
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda life: life.close(), lifetimes))
            removed_s = time.perf_counter() - idle
        time.sleep(max(0, idle + GAP - time.perf_counter()))
        arrival = time.perf_counter()
        if not GAP <= arrival - idle <= GAP + .75 or (removed_s is not None and removed_s >= GAP):
            raise RuntimeError("Recovery missed its scheduled window")

        def resume(portfolio):
            before = first[portfolio]
            if policy == "keep":
                next_id = before["id"]
                answer = ask_tool(before["name"], TOOLS[1], before["session"], portfolio)
                finished = time.perf_counter()
            else:
                name = before["name"] + "-next"
                state_dir = root / before["session"] if policy == "save-state" else None
                with sandbox(name, image, script, state_dir) as next_id:
                    answer = ask_tool(name, TOOLS[1], before["session"], portfolio)
                    finished = time.perf_counter()
                    if policy == "save-state":
                        foreign = ask_tool(name, TOOLS[1], first[1 - portfolio]["session"], portfolio)
                        if foreign != {"status": "state_mismatch"}:
                            raise RuntimeError("Report accepted a different session identifier")
                if next_id == before["id"]:
                    raise RuntimeError("Expected a replacement container")
            if policy == "lose-state":
                if answer != {"status": "state_missing"}:
                    raise RuntimeError(f"Unexpected nonpersistent state: {answer}")
            else:
                validate_rank(answer, portfolio, before["state"]["sha256"])
            record = {"portfolio": portfolio, "first_id": before["id"], "second_id": next_id,
                      "first": before["state"], "second": answer, "response_s": finished - arrival}
            if policy == "save-state":
                record["foreign_session_check"] = foreign
            return record

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(resume, range(2)))
    return {"policy": policy, "actual_gap_s": arrival - idle, "removed_s": removed_s, "sessions": result}


def run(output, blocks):
    output.mkdir(parents=True, exist_ok=False)
    reference = json.loads((ROUND_ONE / "meta.json").read_text())
    image = cli("image", "inspect", IMAGE, "--format", "{{.Id}}").stdout.strip()
    if image != reference["image"]["Id"]:
        raise RuntimeError(f"Round-one image mismatch: {image}")
    runtime = json.loads(cli("info", "--format", "{{json .Runtimes}}").stdout)["runsc"]
    if "--platform=systrap" not in runtime["runtimeArgs"]:
        raise RuntimeError("Expected systrap")
    if "Seccomp_filters:\t0" not in Path("/proc/self/status").read_text().splitlines():
        raise RuntimeError("This WSL process still inherits a seccomp filter")
    sources = [Path(__file__), ROOT / "image/workload.py"]
    sources.extend(ROOT / "run" / name for name in
                   ("experiment.py", "session_reuse.py", "state_tools.py", "local_model_demo.py"))
    order = list(POLICIES)
    random.Random(20261206).shuffle(order)
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(), "kernel": platform.release(),
        "image": image, "runtime": runtime["runtimeArgs"], "ttl_s": TTL, "gap_s": GAP,
        "docker_version": cli("version", "--format", "{{.Server.Version}}").stdout.strip(),
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True).strip(),
        "blocks": blocks, "initial_order": order, "base_commit": subprocess.check_output(
            ["git", "-c", f"safe.directory={ROOT.parent}", "-C", str(ROOT), "rev-parse", "HEAD"],
            text=True).strip(),
        "source_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sources},
    }
    (output / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    prefix = "ail-state-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix="ail-state-") as work:
        root = Path(work)
        root.chmod(0o755)
        script = root / "state_tools.py"
        shutil.copyfile(ROOT / "run/state_tools.py", script)
        script.chmod(0o444)
        with (output / "trials.jsonl").open("w") as records:
            for block in range(blocks + 1):
                offset = (block - 1) % len(order) if block else 0
                for position, policy in enumerate(order[offset:] + order[:offset], 1):
                    record = trial(root, f"{prefix}-{block}-{position}", image, script, policy)
                    records.write(json.dumps({"block": block, "position": position, **record}) + "\n")
                    records.flush()
                print(f"Round {block}/{blocks}: all three state policies passed", flush=True)
        from local_model_demo import demo
        if (MODEL_BASE / MODEL_NAME).is_file():
            demo(output, root, prefix, image, script)
        else:
            print("Local model unavailable; completed the fixed-tool experiment.", flush=True)
    if cli("ps", "-aq", "--filter", f"name={prefix}").stdout.strip():
        raise RuntimeError("Experiment containers remain")
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(), "formal_trials": blocks * len(order),
        "formal_sessions": blocks * len(order) * 2, "no_residual": True,
    }, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blocks", type=int, choices=(6, 12), default=6)
    args = parser.parse_args()
    run(args.out.resolve(), args.blocks)
