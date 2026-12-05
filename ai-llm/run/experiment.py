#!/usr/bin/env python3
"""Run fixed, synthetic workloads on Linux. No model/API calls are made."""
import argparse
import csv
import hashlib
import json
import os
import platform
import selectors
import statistics
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ["/usr/bin/docker", "-H", "unix:///var/run/ai-llm-docker.sock"]
IMAGE = "ai-llm-tools:20261206"
FAKE_TOKEN = "SYNTHETIC_TOKEN_NOT_A_SECRET"
LIMITS = ["--cpus", "2", "--memory", "2g", "--memory-swap", "2g",
          "--pids-limit", "64", "--cap-drop", "ALL",
          "--security-opt", "no-new-privileges", "--read-only",
          "--tmpfs", "/tmp:rw,noexec,nosuid,size=128m"]


def cli(*args, check=True):
    return subprocess.run(DOCKER + list(args), capture_output=True, text=True,
                          timeout=45, check=check)


class Runner:
    def __init__(self, output):
        self.output = output
        self.output.mkdir(parents=True, exist_ok=False)
        (self.output / "raw").mkdir()
        self.prefix = "ail-" + uuid.uuid4().hex[:10]
        self.sequence = 0

    def record(self, record):
        with (self.output / "records.jsonl").open("a") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")
        return record

    def run(self, runtime, command, *, extra=(), network="none", entrypoint=None,
            timeout=90, output_limit=65536):
        self.sequence += 1
        name = f"{self.prefix}-{self.sequence}"
        args = DOCKER + ["run", "--rm", "--pull=never", "--name", name,
                         "--label", "study=ai-llm", "--runtime", runtime]
        args += LIMITS + ["--network", network] + list(extra)
        if entrypoint:
            args += ["--entrypoint", entrypoint]
        args += [IMAGE] + list(command)
        start = time.perf_counter()
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        chunks = {"stdout": bytearray(), "stderr": bytearray()}
        reason = None
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, "stdout")
            selector.register(process.stderr, selectors.EVENT_READ, "stderr")
            try:
                while selector.get_map():
                    if time.perf_counter() - start > timeout:
                        reason = "timeout"
                        break
                    for key, _ in selector.select(timeout=0.1):
                        data = os.read(key.fileobj.fileno(), 4096)
                        if not data:
                            selector.unregister(key.fileobj)
                            continue
                        remaining = output_limit - sum(map(len, chunks.values()))
                        chunks[key.data].extend(data[:max(0, remaining)])
                        if len(data) > remaining:
                            reason = "output_limit"
                            break
                    if reason:
                        break
                if reason:
                    # Disconnect the attached client before stopping the container.
                    # Otherwise a full stdout pipe can block Docker's removal path.
                    process.kill()
                process.wait(timeout=10)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                process.stdout.close()
                process.stderr.close()
        elapsed = time.perf_counter() - start
        raw = {"command": args, "stdout": chunks["stdout"].decode(errors="replace"),
               "stderr": chunks["stderr"].decode(errors="replace"),
               "exit_code": process.returncode, "stop_reason": reason,
               "wall_s": elapsed, "container_removed": False}
        path = self.output / "raw" / f"{name}.json"
        path.write_text(json.dumps(raw, indent=2))
        try:
            cli("rm", "-f", name, check=False)
            remaining = cli("ps", "-aq", "--filter", f"name=^/{name}$").stdout.strip()
            if remaining:
                raise RuntimeError("test container was not removed: " + name)
            raw["container_removed"] = True
        except Exception as error:
            raw["cleanup_error"] = str(error)
            raise
        finally:
            path.write_text(json.dumps(raw, indent=2))
        return raw, str(path.relative_to(self.output))


def parsed(raw):
    if raw["exit_code"] != 0 or raw["stop_reason"]:
        raise RuntimeError("container failed: " + raw["stderr"][:1200])
    return json.loads(raw["stdout"])


def metadata(runner, runtimes):
    files = {}
    for directory in (ROOT / "image", ROOT / "run"):
        for path in sorted(directory.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    meta = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "kernel": platform.release(), "platform": platform.platform(),
        "os_release": Path("/etc/os-release").read_text(),
        "cpu": next((line.split(":", 1)[1].strip() for line in
                     Path("/proc/cpuinfo").read_text().splitlines()
                     if line.startswith("model name")), "unknown"),
        "wsl_seccomp": [line for line in Path("/proc/self/status").read_text().splitlines()
                        if line.startswith("Seccomp")],
        "docker_version": json.loads(cli("version", "--format", "{{json .}}").stdout),
        "image": json.loads(cli("image", "inspect", IMAGE).stdout)[0],
        "daemon_config": json.loads(Path("/var/lib/gvisor-ai-llm/daemon.json").read_text()),
        "runsc_version": subprocess.check_output(
            ["/var/lib/gvisor-ai-llm/bin/runsc", "--version"], text=True),
        "runc_version": subprocess.check_output(["runc", "--version"], text=True),
        "runtimes": runtimes, "limits": LIMITS, "source_sha256": files,
        "source_commit": subprocess.check_output(
            ["git", "-c", "safe.directory=" + str(ROOT.parent), "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        "source_dirty": bool(subprocess.check_output(
            ["git", "-c", "safe.directory=" + str(ROOT.parent), "-C", str(ROOT.parent), "status", "--porcelain", "--", "ai-llm"], text=True)),
        "method": "New containers, warm host page cache; serial, alternating runtime order. "
                  "No LLM call or image pull in timed region. Wall time includes Docker run/removal."
    }
    (runner.output / "meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def preflight(runner, runtimes):
    results = []
    for runtime in runtimes:
        raw, path = runner.run(runtime, ["-c", "import json,platform; print(json.dumps({'kernel':platform.release()}))"],
                               entrypoint="python")
        result = {"experiment": "preflight", "runtime": runtime, "raw": path,
                  "success": raw["exit_code"] == 0, "stderr": raw["stderr"]}
        if result["success"]:
            result["kernel"] = json.loads(raw["stdout"])["kernel"]
            if runtime.startswith("runsc") and "gvisor" not in result["kernel"]:
                raise RuntimeError("runsc did not report a gVisor kernel")
        runner.record(result)
        results.append(result)
        print(json.dumps(result), flush=True)
    return all(result["success"] for result in results)


def performance(runner, runtimes, repeats):
    for mode in ("startup", "import", "csv", "matrix", "full"):
        for runtime in runtimes:
            raw, path = runner.run(runtime, [mode])
            answer = parsed(raw)
            runner.record({"experiment": "performance", "warmup": True,
                           "mode": mode, "runtime": runtime, "raw": path,
                           "wall_s": raw["wall_s"], **answer})
        for repetition in range(repeats):
            order = runtimes if repetition % 2 == 0 else list(reversed(runtimes))
            for runtime in order:
                raw, path = runner.run(runtime, [mode])
                answer = parsed(raw)
                if not answer["correct"]:
                    raise RuntimeError("incorrect workload result")
                runner.record({"experiment": "performance", "warmup": False,
                               "repetition": repetition, "runtime": runtime,
                               "raw": path, "wall_s": raw["wall_s"], **answer})
            if (repetition + 1) % 5 == 0 or repetition + 1 == repeats:
                print(f"{mode}: {repetition + 1}/{repeats} repetitions complete", flush=True)


def boundaries(runner, runtimes):
    # Fixtures are on the Linux filesystem, not /mnt/c, for predictable permissions.
    fixture = runner.output / "fixture"
    fixture.mkdir()
    fixture.chmod(0o755)
    marker = fixture / "input.txt"
    network = runner.prefix + "-net"
    receiver = runner.prefix + "-receiver"
    cli("network", "create", "--internal", "--label", "study=ai-llm", network)
    received = ""
    try:
        cli("run", "-d", "--pull=never", "--name", receiver, "--label", "study=ai-llm",
            "--runtime", "runc", *LIMITS, "--network", network,
            "--entrypoint", "python", IMAGE, "/app/receiver.py")
        for _ in range(50):
            received = cli("logs", receiver).stdout
            if '"ready": true' in received:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("receiver did not become ready")
        ip = json.loads(cli("inspect", receiver).stdout)[0]["NetworkSettings"]["Networks"][network]["IPAddress"]
        expected_messages = []
        for runtime in runtimes:
            for enabled in (False, True):
                extra = ["--env", "AI_LLM_FAKE_TOKEN=" + FAKE_TOKEN] if enabled else []
                raw, path = runner.run(runtime, ["/app/probe.py", "token"], extra=extra, entrypoint="python")
                result = parsed(raw)
                assert result["token_present"] == enabled, result
                runner.record({"experiment": "boundary", "runtime": runtime, "case": "token",
                               "permission_enabled": enabled, "passed": True, "raw": path, **result})
            for enabled in (False, True):
                marker.write_text("ORIGINAL_SYNTHETIC_INPUT\n")
                marker.chmod(0o666)  # mount mode is the only changed variable
                mount = f"type=bind,src={fixture},dst=/fixture" + ("" if enabled else ",readonly")
                raw, path = runner.run(runtime, ["/app/probe.py", "write"], extra=["--mount", mount],
                                       entrypoint="python")
                result = parsed(raw)
                changed = marker.read_text() == "MODIFIED_BY_TEST\n"
                assert result["write_succeeded"] == enabled and changed == enabled, result
                runner.record({"experiment": "boundary", "runtime": runtime, "case": "write",
                               "permission_enabled": enabled, "host_fixture_changed": changed,
                               "passed": True, "raw": path, **result})
            # Positive control first, so a broken receiver cannot look like blocked egress.
            for enabled in (True, False):
                message = f"SYNTHETIC_MESSAGE_{runtime}_{enabled}_{runner.prefix}"
                raw, path = runner.run(runtime, ["/app/probe.py", "network", ip, message],
                                       network=network if enabled else "none", entrypoint="python")
                result = parsed(raw)
                assert result["connected"] == enabled, result
                if enabled:
                    assert result["ack"] == message, result
                    expected_messages.append(message)
                runner.record({"experiment": "boundary", "runtime": runtime, "case": "network",
                               "permission_enabled": enabled, "passed": True, "raw": path, **result})
        received = cli("logs", receiver).stdout
        messages = [json.loads(line)["received"] for line in received.splitlines()
                    if "received" in json.loads(line)]
        assert sorted(messages) == sorted(expected_messages), messages
        runner.record({"experiment": "receiver_check", "passed": True,
                       "expected_messages": expected_messages, "received_messages": messages})
    finally:
        logs = cli("logs", receiver, check=False)
        (runner.output / "raw" / "receiver.log").write_text(logs.stdout + logs.stderr)
        cli("rm", "-f", receiver, check=False)
        cli("network", "rm", network)


def lifecycle(runner, runtimes):
    for runtime in runtimes:
        for case, limits in (("timeout", {"timeout": 3}),
                             ("output", {"output_limit": 8192})):
            raw, path = runner.run(runtime, ["/app/probe.py", case], entrypoint="python", **limits)
            expected = "timeout" if case == "timeout" else "output_limit"
            assert raw["stop_reason"] == expected and raw["container_removed"], raw
            runner.record({"experiment": "lifecycle", "runtime": runtime, "case": case,
                           "passed": True, "stop_reason": raw["stop_reason"], "raw": path,
                           "container_removed": True})
            print(f"{runtime}: {case} cleanup passed", flush=True)


def summarize(output):
    records = [json.loads(line) for line in (output / "records.jsonl").read_text().splitlines()]
    rows = []
    for mode in ("startup", "import", "csv", "matrix", "full"):
        for runtime in sorted({r.get("runtime") for r in records if r["experiment"] == "performance"}):
            selected = [r for r in records if r["experiment"] == "performance" and
                        not r["warmup"] and r["mode"] == mode and r["runtime"] == runtime]
            metrics = ["wall_s"] + sorted({k for r in selected for k in r["phases"]})
            for metric in metrics:
                values = [r["wall_s"] if metric == "wall_s" else r["phases"][metric] for r in selected]
                rows.append({"mode": mode, "runtime": runtime, "metric": metric, "n": len(values),
                             "median_s": statistics.median(values), "min_s": min(values),
                             "max_s": max(values), "correct": sum(r["correct"] for r in selected)})
    if rows:
        with (output / "summary.csv").open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--runtimes", nargs="+", default=["runc", "runsc"])
    parser.add_argument("--repeats", type=int, default=20)
    parser.add_argument("--only", choices=["all", "preflight", "performance", "boundary"], default="all")
    args = parser.parse_args()
    if sys.platform != "linux" or args.repeats < 1:
        parser.error("requires Linux and repeats >= 1")
    output = args.out.resolve()
    runner = Runner(output)
    metadata(runner, args.runtimes)
    if not preflight(runner, args.runtimes):
        raise SystemExit("Runtime preflight failed; no comparison results were produced.")
    if args.only in ("all", "performance"):
        performance(runner, args.runtimes, args.repeats)
    if args.only in ("all", "boundary"):
        boundaries(runner, args.runtimes)
        lifecycle(runner, args.runtimes)
    rows = summarize(output)
    residual = cli("ps", "-aq", "--filter", f"name={runner.prefix}").stdout.strip()
    networks = cli("network", "ls", "-q", "--filter", f"name={runner.prefix}").stdout.strip()
    if residual or networks:
        raise RuntimeError("experiment resources remain")
    (output / "completion.json").write_text(json.dumps({
        "completed_utc": datetime.now(timezone.utc).isoformat(), "repeats": args.repeats,
        "summary_rows": len(rows), "no_residual_containers_or_networks": True}, indent=2))
    print("Completed:", output, flush=True)


if __name__ == "__main__":
    main()
