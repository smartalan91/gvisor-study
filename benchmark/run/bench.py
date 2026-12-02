#!/usr/bin/env python3
"""Run the benchmark suite under each container runtime and record the results.

Run as root inside the benchmark environment, after run/build_image.sh:

    python3 bench.py --out ../results/<name>              full run, about 35 minutes
    python3 bench.py --out /tmp/try --quick               short smoke run
    python3 bench.py --out /tmp/try --only micro,fio --runtimes runc,runsc

Each measurement is appended to <out>/records.jsonl as soon as it is taken, so
an interrupted run keeps what it measured. <out>/summary.csv holds the median
per metric and runtime, <out>/meta.json the versions and settings, and
<out>/raw/ the unprocessed output of every container.

Only the Python standard library is used.
"""
import argparse
import csv
import datetime
import json
import os
import re
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

IMAGE = "vt-bench:latest"
TINY_IMAGE = "alpine:latest"
ALL_RUNTIMES = ["runc", "runsc", "runsc-kvm", "kata"]
# Every benchmark container gets the same limits, so no runtime wins by using more cores.
LIMITS = ["--cpus", "2", "--memory", "2g"]
VOLUME = "/var/lib/vtbench/vol"  # host directory bind-mounted at /data
NAME_PREFIX = "vtb-"


class BenchError(Exception):
    pass


# --------------------------------------------------------------------------- helpers

def run(cmd, timeout):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise BenchError(f"timed out after {timeout}s: {' '.join(cmd[:8])} ...")


def remove_container(name):
    subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True)


def docker_run(ctx, runtime, name, command, *, image=IMAGE, extra=(), limits=True,
               detach=False, timeout=300):
    """Start a container. Foreground runs return stdout; detached runs return the container id."""
    cmd = ["docker", "run", "-d" if detach else "--rm", "--name", name, "--runtime", runtime]
    if limits:
        cmd += LIMITS
    cmd += list(extra) + [image] + list(command)
    try:
        proc = run(cmd, timeout)
    except BenchError:
        remove_container(name)
        raise
    if not detach:
        ctx.save_raw(name, proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr.strip() else ""))
    if proc.returncode != 0:
        remove_container(name)
        raise BenchError(f"docker run failed ({proc.returncode}): {first_error_line(proc.stderr)}")
    return proc.stdout


def first_error_line(stderr):
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return lines[0][-300:] if lines else "(no error output)"


def container_ip(name):
    out = run(["docker", "inspect", "-f",
               "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", name], 30).stdout.strip()
    if not out:
        raise BenchError(f"no IP address for {name}")
    return out


def wait_for_port(ip, port, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            socket.create_connection((ip, port), timeout=1).close()
            return
        except OSError:
            time.sleep(0.2)
    raise BenchError(f"{ip}:{port} did not open within {seconds}s")


def json_lines(text):
    """Parse every line of text that is a JSON object; ignore the rest."""
    found = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                found.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return found


# --------------------------------------------------------------------------- benchmarks
# Each returns a list of (metric, unit, value, extra) tuples for one runtime and repetition.

def bench_startup(ctx, rt, rep):
    """Wall-clock time of `docker run --rm alpine true`, with default settings and no limits."""
    name = f"{NAME_PREFIX}startup-{rt}-{rep}"
    cmd = ["docker", "run", "--rm", "--name", name, "--runtime", rt, TINY_IMAGE, "true"]
    start = time.perf_counter()
    proc = run(cmd, 120)
    elapsed = time.perf_counter() - start
    if proc.returncode != 0:
        remove_container(name)
        raise BenchError(f"docker run failed ({proc.returncode}): {first_error_line(proc.stderr)}")
    return [("startup", "s", elapsed, {})]


def bench_micro(ctx, rt, rep):
    """System call, memory mapping and CPU micro-benchmarks, all in one container."""
    d = ctx.micro_seconds
    script = (f"syscall_bench {d} && mmap_bench map {d} && mmap_bench touch {d} "
              f"&& cpu_bench {ctx.cpu_reps}")
    out = docker_run(ctx, rt, f"{NAME_PREFIX}micro-{rt}-{rep}", ["sh", "-c", script])
    pick = {
        "syscall_getppid": ("syscall_getppid", "ns", "ns_per_call"),
        "syscall_getppid_indirect": ("syscall_getppid_indirect", "ns", "ns_per_call"),
        "mmap_map": ("mmap_map", "ns", "ns_per_iteration"),
        "mmap_touch": ("mmap_touch_page", "ns", "ns_per_page"),
        "cpu_matmul": ("cpu_matmul", "s", "seconds"),
    }
    results = [(pick[r["bench"]][0], pick[r["bench"]][1], r[pick[r["bench"]][2]], {})
               for r in json_lines(out) if r.get("bench") in pick]
    if len(results) != len(pick):
        raise BenchError(f"expected {len(pick)} results, got {len(results)}")
    return results


def bench_files(ctx, rt, rep):
    """open/close and create/write/unlink on three locations: image rootfs, bind mount, tmpfs."""
    d = ctx.micro_seconds
    script = " && ".join([
        "cp /opt/vtbench/testfile /scratch/testfile",
        f"files_bench openclose /opt/vtbench/testfile rootfs {d}",
        f"files_bench openclose /data/testfile bind {d}",
        f"files_bench openclose /scratch/testfile tmpfs {d}",
        f"files_bench createunlink /opt/vtbench/scratch rootfs {d}",
        f"files_bench createunlink /data bind {d}",
        f"files_bench createunlink /scratch tmpfs {d}",
    ])
    out = docker_run(ctx, rt, f"{NAME_PREFIX}files-{rt}-{rep}", ["sh", "-c", script],
                     extra=["-v", f"{VOLUME}:/data", "--tmpfs", "/scratch"])
    results = [(r["bench"], "ns", r["ns_per_op"], {})
               for r in json_lines(out) if str(r.get("bench", "")).startswith("files_")]
    if len(results) != 6:
        raise BenchError(f"expected 6 results, got {len(results)}")
    return results


def bench_fio(ctx, rt, rep):
    """Buffered fio jobs on the bind-mounted directory. One container per job.

    The host page cache is left hot (--invalidate=0). Otherwise fio drops the
    cache before reading, which only takes effect for runc: gVisor and Kata keep
    serving from caches fio cannot reach, and would look faster than native.
    With the cache hot, every runtime is measured on its I/O path, not on the disk.
    """
    data_file = Path(VOLUME) / "fio.dat"
    data_file.unlink(missing_ok=True)
    jobs = [  # name, rw, block size, fsync at end, reported figure
        ("fio_seqwrite", "write", "1M", 1, "bw"),
        ("fio_seqread", "read", "1M", 0, "bw"),
        ("fio_randwrite", "randwrite", "4k", 1, "iops"),
        ("fio_randread", "randread", "4k", 0, "iops"),
    ]
    results = []
    try:
        for metric, rw, bs, end_fsync, figure in jobs:
            cmd = ["fio", f"--name={metric}", "--filename=/data/fio.dat", f"--size={ctx.fio_size}",
                   f"--rw={rw}", f"--bs={bs}", "--ioengine=psync", "--direct=0", "--invalidate=0",
                   f"--runtime={ctx.fio_seconds}", "--time_based", f"--end_fsync={end_fsync}",
                   "--output-format=json"]
            out = docker_run(ctx, rt, f"{NAME_PREFIX}{metric}-{rt}-{rep}", cmd,
                             extra=["-v", f"{VOLUME}:/data"])
            start = out.find("{")
            if start < 0:
                raise BenchError(f"{metric}: no JSON in fio output")
            job = json.loads(out[start:])["jobs"][0]
            side = job["write" if "write" in rw else "read"]
            if figure == "bw":
                results.append((metric, "MiB/s", side["bw"] / 1024.0, {}))
            else:
                results.append((metric, "IOPS", side["iops"], {}))
    finally:
        data_file.unlink(missing_ok=True)
    return results


def bench_iperf(ctx, rt, rep):
    """TCP throughput between a server under the tested runtime and a plain runc client."""
    server = f"{NAME_PREFIX}iperf-{rt}-{rep}"
    docker_run(ctx, rt, server, ["iperf3", "-s"], detach=True)
    results = []
    try:
        ip = container_ip(server)
        for metric, flags in (("iperf_into_container", []), ("iperf_out_of_container", ["-R"])):
            data = None
            for attempt in range(20):  # the server may still be starting
                out = run(["docker", "run", "--rm", "--name", f"{server}-client", IMAGE, "iperf3",
                           "-c", ip, "-t", str(ctx.net_seconds), "-J"] + flags,
                          ctx.net_seconds + 60).stdout
                try:
                    data = json.loads(out)
                except json.JSONDecodeError:
                    data = None
                if data and "error" not in data:
                    break
                data = None
                time.sleep(0.5)
            if data is None:
                raise BenchError(f"{metric}: iperf3 client never connected")
            ctx.save_raw(f"{server}-{metric}", out)
            results.append((metric, "Gbit/s", data["end"]["sum_received"]["bits_per_second"] / 1e9, {}))
    finally:
        remove_container(server)
        remove_container(f"{server}-client")
    return results


_WRK_UNITS = {"us": 1e-3, "ms": 1.0, "s": 1e3, "m": 6e4}


def parse_wrk(text):
    rps = re.search(r"^Requests/sec:\s+([\d.]+)", text, re.M)
    if not rps:
        raise BenchError("no Requests/sec line in wrk output")
    parsed = {"rps": float(rps.group(1))}
    for pct in ("50", "99"):
        m = re.search(rf"^\s*{pct}%\s+([\d.]+)(us|ms|s|m)\s*$", text, re.M)
        if m:
            parsed[f"p{pct}_ms"] = float(m.group(1)) * _WRK_UNITS[m.group(2)]
    errors = re.search(r"Socket errors: connect (\d+), read (\d+), write (\d+), timeout (\d+)", text)
    parsed["socket_errors"] = sum(int(x) for x in errors.groups()) if errors else 0
    bad = re.search(r"Non-2xx or 3xx responses: (\d+)", text)
    parsed["non_2xx"] = int(bad.group(1)) if bad else 0
    return parsed


def bench_http(ctx, rt, rep):
    """nginx under the tested runtime serving a 1 KiB file to wrk in a plain runc container."""
    server = f"{NAME_PREFIX}nginx-{rt}-{rep}"
    docker_run(ctx, rt, server, ["nginx", "-c", "/etc/vtbench/nginx.conf", "-g", "daemon off;"],
               detach=True)
    results = []
    try:
        ip = container_ip(server)
        wait_for_port(ip, 80)
        variants = (("http_keepalive", [], ctx.net_seconds),
                    ("http_newconn", ["-H", "Connection: close"], max(2, ctx.net_seconds // 2)))
        for metric, headers, seconds in variants:
            # The port is spelled out because the slim image has no /etc/services
            # for wrk to look up "http" in.
            proc = run(["docker", "run", "--rm", "--name", f"{server}-client", IMAGE, "wrk",
                        "-t4", "-c64", f"-d{seconds}s", "--latency"] + headers +
                       [f"http://{ip}:80/1k.bin"], seconds + 60)
            out = proc.stdout
            ctx.save_raw(f"{server}-{metric}", out + proc.stderr)
            if proc.returncode != 0:
                raise BenchError(f"wrk failed: {(proc.stderr or out).strip()[-200:]}")
            w = parse_wrk(out)
            extra = {"socket_errors": w["socket_errors"], "non_2xx": w["non_2xx"]}
            results.append((f"{metric}_rps", "req/s", w["rps"], extra))
            for pct in ("p50", "p99"):
                if f"{pct}_ms" in w:
                    results.append((f"{metric}_{pct}", "ms", w[f"{pct}_ms"], {}))
    finally:
        remove_container(server)
        remove_container(f"{server}-client")
    return results


def process_table():
    """pid -> (parent pid, command name, command line) for every process."""
    table = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            stat = Path(f"/proc/{entry}/stat").read_text()
            cmdline = Path(f"/proc/{entry}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        # comm sits in parentheses and may itself contain spaces or parentheses
        comm = stat[stat.index("(") + 1:stat.rindex(")")]
        ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        table[int(entry)] = (ppid, comm, cmdline)
    return table


def pss_kb(pid):
    try:
        for line in Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
            if line.startswith("Pss:"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


def bench_memory(ctx, rt, rep):
    """Host memory (PSS) of everything that exists because of one idle container.

    The containerd shim and all its descendants are counted: the container's own
    process for runc, the Sentry and Gofer for gVisor, QEMU and virtiofsd for Kata.
    """
    name = f"{NAME_PREFIX}mem-{rt}-{rep}"
    cid = docker_run(ctx, rt, name, ["sleep", "3600"], image=TINY_IMAGE, limits=False,
                     detach=True).strip()
    try:
        time.sleep(ctx.settle_seconds)
        table = process_table()
        shims = [pid for pid, (_, _, cmdline) in table.items()
                 if "containerd-shim" in cmdline and cid in cmdline]
        if not shims:
            raise BenchError("containerd shim not found")
        members, frontier = set(shims), set(shims)
        while frontier:
            frontier = {pid for pid, (ppid, _, _) in table.items() if ppid in frontier} - members
            members |= frontier
        by_command = {}
        for pid in members:
            comm = table[pid][1]
            by_command[comm] = by_command.get(comm, 0) + pss_kb(pid)
        total_kb = sum(by_command.values())
        shim_kb = sum(kb for comm, kb in by_command.items() if comm.startswith("containerd-shim"))
    finally:
        remove_container(name)
    return [("mem_idle_total", "MiB", total_kb / 1024.0, {"pss_kb_by_command": by_command}),
            ("mem_idle_without_shim", "MiB", (total_kb - shim_kb) / 1024.0, {})]


GROUPS = {  # name -> (function, repetitions in a full run)
    "startup": (bench_startup, 20),
    "micro": (bench_micro, 5),
    "files": (bench_files, 5),
    "fio": (bench_fio, 5),
    "iperf": (bench_iperf, 3),
    "http": (bench_http, 3),
    "memory": (bench_memory, 3),
}


# --------------------------------------------------------------------------- run control

class Context:
    def __init__(self, out, quick):
        self.out = out
        self.raw = out / "raw"
        self.raw.mkdir(parents=True, exist_ok=True)
        self.records_path = out / "records.jsonl"
        self.records = []
        self.errors = 0
        self.quick = quick
        self.micro_seconds = 0.5 if quick else 2
        self.cpu_reps = 8 if quick else 60
        self.fio_seconds = 2 if quick else 8
        self.fio_size = "64m" if quick else "256m"
        self.net_seconds = 2 if quick else 10
        self.settle_seconds = 2 if quick else 5

    def save_raw(self, name, text):
        (self.raw / f"{name}.txt").write_text(text)

    def record(self, group, rt, rep, metric, unit, value, extra):
        rec = {"group": group, "metric": metric, "unit": unit, "runtime": rt, "rep": rep,
               "value": value, "time": datetime.datetime.now().isoformat(timespec="seconds")}
        if extra:
            rec["extra"] = extra
        self.records.append(rec)
        with self.records_path.open("a") as f:
            f.write(json.dumps(rec) + "\n")

    def record_error(self, group, rt, rep, message):
        self.errors += 1
        rec = {"group": group, "runtime": rt, "rep": rep, "error": message,
               "time": datetime.datetime.now().isoformat(timespec="seconds")}
        with self.records_path.open("a") as f:
            f.write(json.dumps(rec) + "\n")


def first_line(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip().splitlines()[0]
    except (OSError, IndexError, subprocess.TimeoutExpired):
        return None


def seccomp_filters_on_init():
    for line in Path("/proc/1/status").read_text().splitlines():
        if line.startswith("Seccomp_filters:"):
            return int(line.split()[1])
    return None


def collect_meta(args, runtimes, groups):
    cpu = None
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    daemon = Path("/etc/docker/daemon.json")
    kata = Path("/opt/kata/VERSION")
    return {
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
        "quick": args.quick,
        "runtimes": runtimes,
        "groups": groups,
        "container_limits": LIMITS,
        "kernel": os.uname().release,
        "cpu": cpu,
        "cpus_visible": os.cpu_count(),
        "mem_total_kb": int(Path("/proc/meminfo").read_text().split()[1]),
        "seccomp_filters_on_pid1": seccomp_filters_on_init(),
        "docker": first_line(["docker", "version", "--format", "{{.Server.Version}}"]),
        "runsc": first_line(["runsc", "--version"]),
        "kata": kata.read_text().strip() if kata.exists() else None,
        "docker_runtimes_config": json.loads(daemon.read_text()).get("runtimes") if daemon.exists() else None,
        "images": {img: first_line(["docker", "image", "inspect", "-f", "{{.Id}}", img])
                   for img in (IMAGE, TINY_IMAGE)},
    }


def summarize(ctx, runtimes):
    """Median per metric and runtime, written to summary.csv and printed."""
    grouped = {}
    for rec in ctx.records:
        grouped.setdefault((rec["group"], rec["metric"], rec["unit"]), {}) \
               .setdefault(rec["runtime"], []).append(rec["value"])
    rows = []
    for (group, metric, unit), per_rt in grouped.items():
        for rt in runtimes:
            values = per_rt.get(rt)
            if not values:
                continue
            rows.append({"group": group, "metric": metric, "unit": unit, "runtime": rt,
                         "n": len(values), "median": statistics.median(values),
                         "min": min(values), "max": max(values),
                         "stdev": statistics.stdev(values) if len(values) > 1 else 0.0})
    with (ctx.out / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["group", "metric", "unit", "runtime", "n",
                                               "median", "min", "max", "stdev"])
        writer.writeheader()
        writer.writerows(rows)

    print("\nMedians (ratio to runc in parentheses)")
    print(f"{'metric':<28}{'unit':<8}" + "".join(f"{rt:>22}" for rt in runtimes))
    for (group, metric, unit), per_rt in grouped.items():
        base = statistics.median(per_rt["runc"]) if per_rt.get("runc") else None
        cells = []
        for rt in runtimes:
            if not per_rt.get(rt):
                cells.append(f"{'-':>22}")
                continue
            med = statistics.median(per_rt[rt])
            ratio = f" ({med / base:.2f}x)" if base else ""
            cells.append(f"{med:>12.4g}{ratio:>10}")
        print(f"{metric:<28}{unit:<8}" + "".join(cells))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", required=True, type=Path, help="directory for the results")
    parser.add_argument("--quick", action="store_true", help="short durations, one repetition")
    parser.add_argument("--runtimes", default=",".join(ALL_RUNTIMES))
    parser.add_argument("--only", default=",".join(GROUPS), help="comma-separated benchmark groups")
    parser.add_argument("--allow-seccomp-filter", action="store_true",
                        help="run even though PID 1 carries a seccomp filter (results are distorted)")
    args = parser.parse_args()

    runtimes = [r for r in args.runtimes.split(",") if r]
    groups = [g for g in args.only.split(",") if g]
    for g in groups:
        if g not in GROUPS:
            sys.exit(f"unknown group {g!r}; choose from {', '.join(GROUPS)}")
    if os.geteuid() != 0:
        sys.exit("run as root: the memory benchmark reads other processes' /proc entries")

    filters = seccomp_filters_on_init()
    if filters and not args.allow_seccomp_filter:
        sys.exit(f"PID 1 carries {filters} seccomp filter(s). Under WSL2 this means the networking "
                 "mode is not 'none': gVisor's systrap cannot start and every system call is "
                 "slower. Switch modes first (tools/wsl-net.ps1 none), or pass "
                 "--allow-seccomp-filter to run anyway.")

    registered = run(["docker", "info", "--format", "{{json .Runtimes}}"], 60)
    if registered.returncode != 0:
        sys.exit(f"docker is not available: {registered.stderr.strip()}")
    missing = [r for r in runtimes if r not in json.loads(registered.stdout)]
    if missing:
        sys.exit(f"runtimes not registered with Docker: {', '.join(missing)}")
    for image in (IMAGE, TINY_IMAGE):
        if run(["docker", "image", "inspect", image], 60).returncode != 0:
            sys.exit(f"image {image} is missing; run run/build_image.sh first")
    if not (Path(VOLUME) / "testfile").exists():
        sys.exit(f"{VOLUME}/testfile is missing; run run/build_image.sh first")

    stale = run(["docker", "ps", "-aq", "--filter", f"name=^{NAME_PREFIX}"], 60).stdout.split()
    if stale:
        subprocess.run(["docker", "rm", "-f"] + stale, capture_output=True)

    args.out.mkdir(parents=True, exist_ok=True)
    ctx = Context(args.out, args.quick)
    if ctx.records_path.exists():
        sys.exit(f"{ctx.records_path} already exists; choose a new --out directory")
    meta = collect_meta(args, runtimes, groups)
    (args.out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")

    began = time.time()
    print(f"runtimes: {', '.join(runtimes)}   groups: {', '.join(groups)}   quick: {args.quick}", flush=True)

    # One unrecorded container per runtime and image, so first-use set-up costs
    # (image unpacking, caches) do not land on the first measurement.
    for rt in runtimes:
        for image in (TINY_IMAGE, IMAGE):
            try:
                docker_run(ctx, rt, f"{NAME_PREFIX}warmup-{rt}", ["true"], image=image, limits=False)
            except BenchError as e:
                print(f"[warmup] {rt} {image}: FAILED {e}", flush=True)

    for group in groups:
        fn, reps = GROUPS[group]
        if args.quick:
            reps = 3 if group == "startup" else 1
        for rep in range(reps):
            order = runtimes[rep % len(runtimes):] + runtimes[:rep % len(runtimes)]
            for rt in order:
                try:
                    results = fn(ctx, rt, rep)
                except BenchError as e:
                    ctx.record_error(group, rt, rep, str(e))
                    print(f"[{group}] rep {rep + 1}/{reps} {rt}: FAILED {e}", flush=True)
                    continue
                for metric, unit, value, extra in results:
                    ctx.record(group, rt, rep, metric, unit, value, extra)
                shown = ", ".join(f"{m}={v:.4g} {u}" for m, u, v, _ in results)
                print(f"[{group}] rep {rep + 1}/{reps} {rt}: {shown}", flush=True)

    meta["finished"] = datetime.datetime.now().isoformat(timespec="seconds")
    meta["elapsed_seconds"] = round(time.time() - began)
    meta["failed_runs"] = ctx.errors
    (args.out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    summarize(ctx, runtimes)
    print(f"\n{len(ctx.records)} measurements, {ctx.errors} failed runs, "
          f"{meta['elapsed_seconds']} s. Results in {args.out}")


if __name__ == "__main__":
    main()
