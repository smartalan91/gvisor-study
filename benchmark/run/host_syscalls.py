#!/usr/bin/env python3
"""Count the system calls that reach the host kernel while a container runs a fixed workload.

    python3 host_syscalls.py --out /var/lib/vtbench/results/<name>

For each runtime and workload: start a container that waits at a gate, attach bpftrace to
every system-call tracepoint of the host kernel, open the gate, and stop tracing when the
workload reports that it is done. Only the cgroups that hold the container's processes
are kept: the workload itself for runc, the Sentry and Gofer for gVisor, QEMU and
virtiofsd for Kata. Container start-up is not traced.

Run as root in measurement mode. Needs bpftrace (setup/05_tracing.sh). Tracing slows the
workload down, so only the counts mean something here, not how fast the workload ran.
"""
import argparse
import datetime
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from bench import IMAGE, LIMITS, VOLUME, json_lines, process_table, seccomp_filters_on_init

GATE = Path(VOLUME) / "gate"      # /data/gate inside the container
FIO_FILE = Path(VOLUME) / "trace-fio.dat"
NAME = "vtb-trace"
DEFAULT_RUNTIMES = ["runc", "runsc", "runsc-kvm", "kata"]

PROGRAM = """
BEGIN { printf("attached\\n"); }
tracepoint:syscalls:sys_enter_* { @named[cgroup, comm, probe] = count(); }
tracepoint:raw_syscalls:sys_enter { @raw[cgroup] = count(); }
"""


def syscall_ops(out):
    return sum(r["calls"] for r in json_lines(out) if str(r.get("bench", "")).startswith("syscall_"))


def files_ops(out):
    return sum(r["ops"] for r in json_lines(out) if str(r.get("bench", "")).startswith("files_"))


def fio_ops(out):
    start = out.find("{")
    return json.loads(out[start:])["jobs"][0]["read"]["total_ios"] if start >= 0 else None


WORKLOADS = {  # key: (what one operation is, shell command, operations done according to its output)
    "idle": ("（閒置 1 秒）", "sleep 1", lambda out: None),
    "syscall": ("一次 getppid", "syscall_bench 1", syscall_ops),
    "hostfile": ("一次 open + close（bind mount）", "files_bench openclose /data/testfile bind 1", files_ops),
    "fio": ("一次 4 KiB 的 pread（bind mount）",
            "fio --name=trace --filename=/data/trace-fio.dat --size=64m --rw=randread --bs=4k "
            "--ioengine=psync --direct=0 --invalidate=0 --runtime=1 --time_based --output-format=json",
            fio_ops),
}


def sh(cmd, timeout=120):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def wait_for(path, seconds, what):
    deadline = time.time() + seconds
    while not path.exists():
        if time.time() > deadline:
            raise RuntimeError(f"timed out waiting for {what}")
        time.sleep(0.05)


def container_cgroups(cid):
    """The cgroups Docker made for this container, by cgroup id, with the processes in them.

    The processes are found by walking down from the containerd shim, so a runtime that
    parks its helpers somewhere else would show up; a cgroup that is not named after the
    container is reported as skipped rather than counted.
    """
    table = process_table()
    shims = {pid for pid, (_, _, cmdline) in table.items() if "containerd-shim" in cmdline and cid in cmdline}
    if not shims:
        raise RuntimeError("containerd shim not found")
    members, frontier = set(shims), set(shims)
    while frontier:
        frontier = {pid for pid, (ppid, _, _) in table.items() if ppid in frontier} - members
        members |= frontier
    paths = set()
    for pid in members:
        try:
            paths.add(Path(f"/proc/{pid}/cgroup").read_text().strip().split("::", 1)[1])
        except (OSError, IndexError):
            continue
    found, skipped = {}, []
    for path in sorted(paths):
        if cid not in path:  # shared with other services, e.g. the shim under containerd.service
            skipped.append(path)
            continue
        directory = Path("/sys/fs/cgroup") / path.lstrip("/")
        try:
            pids = [int(p) for p in (directory / "cgroup.procs").read_text().split()]
            cgroup_id = directory.stat().st_ino
        except OSError:
            continue
        # pid 0 is a process in another PID namespace, such as a sandboxed helper
        names = sorted({table[pid][1] if pid in table else "(another PID namespace)" for pid in pids})
        found[str(cgroup_id)] = {"path": path, "processes": names}
    if not found:
        raise RuntimeError(f"no cgroup named after the container; processes are in {skipped}")
    return found, skipped


def trace(runtime, workload):
    """One traced run. Returns a record with the host system calls of the container's cgroups."""
    _, command, count_ops = WORKLOADS[workload]
    for mark in ("ready", "go", "done"):
        (GATE / mark).unlink(missing_ok=True)
    script = (f"touch /data/gate/ready; until [ -e /data/gate/go ]; do sleep 0.1; done; "
              f"{command}; touch /data/gate/done; sleep 120")
    sh(["docker", "rm", "-f", NAME])
    started = sh(["docker", "run", "-d", "--name", NAME, f"--runtime={runtime}"] + LIMITS
                 + ["-v", f"{VOLUME}:/data", IMAGE, "sh", "-c", script])
    if started.returncode != 0:
        raise RuntimeError(started.stderr.strip().splitlines()[-1])
    cid = started.stdout.strip()
    tracer = None
    try:
        wait_for(GATE / "ready", 60, "the container to start")
        cgroups, skipped = container_cgroups(cid)
        env = dict(os.environ, BPFTRACE_MAX_MAP_KEYS="200000")  # every cgroup on the host is recorded
        tracer = subprocess.Popen(["bpftrace", "-q", "-f", "json", "-e", PROGRAM], env=env, text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for line in tracer.stdout:  # the BEGIN probe reports in
            if "attached" in line:
                break
        else:
            raise RuntimeError("bpftrace did not start: " + tracer.stderr.read().strip()[-300:])
        time.sleep(2)  # all tracepoints should be live before the workload starts
        (GATE / "go").touch()
        wait_for(GATE / "done", 120, "the workload to finish")
        tracer.send_signal(signal.SIGINT)
        dump, errors = tracer.communicate(timeout=120)
        tracer = None
        output = sh(["docker", "logs", NAME]).stdout
    finally:
        if tracer:
            tracer.kill()
        sh(["docker", "rm", "-f", NAME])

    maps = {}
    for line in dump.splitlines():
        line = line.strip()
        if line.startswith("{"):
            entry = json.loads(line)
            if entry.get("type") == "map":
                maps.update(entry["data"])
    calls = {}  # process name -> system call -> count
    for key, count in maps.get("@named", {}).items():
        cgroup_id, rest = key.split(",", 1)
        comm, probe = rest.rsplit(",", 1)
        if cgroup_id in cgroups:
            name = probe.rsplit("sys_enter_", 1)[-1]
            calls.setdefault(comm, {})[name] = calls.setdefault(comm, {}).get(name, 0) + count
    raw = sum(count for cgroup_id, count in maps.get("@raw", {}).items() if cgroup_id in cgroups)
    return {
        "runtime": runtime, "workload": workload, "command": command,
        "app_operations": count_ops(output),
        "app_results": json_lines(output),  # what the test program printed, one object per test
        "cgroups": cgroups,
        "cgroups_not_counted": skipped,
        "host_calls": calls,
        "host_calls_total": sum(sum(per.values()) for per in calls.values()),
        "host_calls_total_raw_tracepoint": raw,
        "bpftrace_stderr": errors.strip()[-500:],
    }


def merged(record):
    total = {}
    for per in record["host_calls"].values():
        for name, count in per.items():
            total[name] = total.get(name, 0) + count
    return dict(sorted(total.items(), key=lambda item: -item[1]))


def write_summary(path, title, records, meta):
    lines = [f"# {title}", "",
             "容器執行一段固定的工作時，host kernel 從這個容器的行程收到的 system call。"
             "用 bpftrace 掛在 host kernel 所有 system call 的 tracepoint 上計數，"
             "只留下容器行程所在的 cgroup：runc 是容器裡的程式，gVisor 是 Sentry 與 Gofer，"
             "Kata 是 QEMU、virtiofsd 與 Kata 自己的 shim。容器啟動的過程不計入。", "",
             "每次追蹤都包含工作開始前約 2 秒的等待（容器裡每 0.1 秒檢查一次開始訊號），"
             "idle 那一節就是這段等待加上 `sleep 1` 的背景值。", "",
             f"環境：kernel {meta['kernel']}，{meta['runsc']}，{meta['bpftrace']}。"
             "追蹤會拖慢程式，所以這裡只看次數，不看速度。", ""]
    for workload, (operation, command, _) in WORKLOADS.items():
        rows = [r for r in records if r["workload"] == workload]
        if not rows:
            continue
        lines += [f"## {workload}：`{command}`", "",
                  f"程式的一次操作：{operation}", "",
                  "| runtime | 程式做了幾次 | host 收到幾次 system call | 每次操作 | 種類 | 最多的幾種 | 由誰發出 |",
                  "|---|---|---|---|---|---|---|"]
        for r in rows:
            total, calls = r["host_calls_total"], merged(r)
            ops = r["app_operations"]
            per_op = f"{total / ops:.3g}" if ops else "—"
            top = "、".join(f"`{name}` {count / total:.0%}" for name, count in list(calls.items())[:4]) if total else "—"
            by_process = sorted(((sum(per.values()), comm) for comm, per in r["host_calls"].items()), reverse=True)
            who = "、".join(f"{comm} {count / total:.0%}" for count, comm in by_process[:3]) if total else "—"
            done = f"{ops:,}" if ops else "—"
            lines.append(f"| {r['runtime']} | {done} | {total:,} | {per_op} | {len(calls)} | {top} | {who} |")
        lines.append("")
        for r in rows:  # a program that ran several tests: how the operations split between them
            parts = [(res["bench"], res.get("calls", res.get("ops"))) for res in r.get("app_results", [])]
            if len(parts) > 1:
                lines.append(f"- {r['runtime']}：" + "、".join(f"`{bench}` {count:,} 次" for bench, count in parts))
        if lines[-1]:
            lines.append("")
    lines += ["## 容器的 cgroup 裡有哪些行程", "",
              "「由誰發出」那一欄是執行緒的名稱，所以會比這裡的行程名稱細。", "",
              "| runtime | 行程 |", "|---|---|"]
    seen = set()
    for r in records:
        names = sorted({name for info in r["cgroups"].values() for name in info["processes"]} - {"sh", "sleep", "touch"})
        if r["runtime"] in seen:
            continue
        seen.add(r["runtime"])
        lines.append(f"| {r['runtime']} | {'、'.join(names) or '只有容器裡的程式本身'} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True, type=Path, help="directory for the results")
    parser.add_argument("--runtimes", default=",".join(DEFAULT_RUNTIMES))
    parser.add_argument("--only", default=",".join(WORKLOADS), help="comma-separated workloads")
    args = parser.parse_args()
    runtimes = [r for r in args.runtimes.split(",") if r]
    workloads = [w for w in args.only.split(",") if w]

    if os.geteuid() != 0:
        sys.exit("run as root: bpftrace and /proc entries of other processes need it")
    if seccomp_filters_on_init():
        sys.exit("PID 1 carries a seccomp filter; switch WSL to measurement mode first "
                 "(tools/wsl-net.ps1 none)")
    if sh(["bpftrace", "--version"]).returncode != 0:
        sys.exit("bpftrace is missing; run setup/05_tracing.sh while WSL still has network access")

    args.out.mkdir(parents=True, exist_ok=True)
    GATE.mkdir(exist_ok=True)
    os.chmod(GATE, 0o777)
    if "fio" in workloads:  # laid out beforehand, so fio does not write it while being traced
        with FIO_FILE.open("wb") as f:
            f.write(os.urandom(64 << 20))
        os.chmod(FIO_FILE, 0o666)

    meta = {
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
        "kernel": os.uname().release,
        "runsc": sh(["runsc", "--version"]).stdout.splitlines()[0],
        "bpftrace": sh(["bpftrace", "--version"]).stdout.strip(),
        "runtimes": runtimes, "workloads": workloads, "container_limits": LIMITS,
    }
    records = []
    try:
        for workload in workloads:
            for runtime in runtimes:
                try:
                    record = trace(runtime, workload)
                except (RuntimeError, subprocess.TimeoutExpired, OSError) as error:
                    print(f"[{workload}] {runtime}: FAILED {error}", flush=True)
                    continue
                records.append(record)
                calls, total, ops = merged(record), record["host_calls_total"], record["app_operations"]
                per_op = f", {total / ops:.3g} per operation" if ops else ""
                top = ", ".join(f"{name} {count}" for name, count in list(calls.items())[:5])
                print(f"[{workload}] {runtime}: app operations {ops}, host calls {total}{per_op}, "
                      f"{len(calls)} kinds (raw tracepoint {record['host_calls_total_raw_tracepoint']}): {top}",
                      flush=True)
    finally:
        FIO_FILE.unlink(missing_ok=True)
        for mark in ("ready", "go", "done"):
            (GATE / mark).unlink(missing_ok=True)
    (args.out / "host_syscalls.json").write_text(json.dumps({"meta": meta, "runs": records}, indent=1) + "\n")
    write_summary(args.out / "summary.md", f"Host system call 統計：{args.out.name}", records, meta)
    print(f"{len(records)} traced runs. Results in {args.out}")


if __name__ == "__main__":
    main()
