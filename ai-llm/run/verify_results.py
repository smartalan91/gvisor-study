#!/usr/bin/env python3
"""Audit completed artifacts: counts, raw evidence, known answers and summaries."""
import argparse
import csv
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def verify(output):
    output = output.resolve()
    root = Path(__file__).resolve().parents[1]
    meta = json.loads((output / "meta.json").read_text())
    completion = json.loads((output / "completion.json").read_text())
    records = [json.loads(line) for line in (output / "records.jsonl").read_text().splitlines()]
    runtimes = meta["runtimes"]
    repeats = completion["repeats"]
    assert completion["no_residual_containers_or_networks"]
    for filename, expected_hash in meta["source_sha256"].items():
        path = root / filename
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected_hash, filename
    expected_revenue = {str(i): 0 for i in range(4)}
    for i in range(100_000):
        expected_revenue[str(i % 4)] += (1 + i % 7) * (100 + i % 900)
    groups = defaultdict(list)
    preflight = [r for r in records if r["experiment"] == "preflight"]
    assert len(preflight) == len(runtimes) and all(r["success"] for r in preflight)
    for record in records:
        if "raw" not in record:
            continue
        path = (output / record["raw"]).resolve()
        assert path.is_relative_to(output)
        raw = json.loads(path.read_text())
        assert raw["container_removed"], path
        if record["experiment"] != "lifecycle":
            assert raw["exit_code"] == 0 and raw["stop_reason"] is None, path
        if record["experiment"] == "preflight":
            assert json.loads(raw["stdout"])["kernel"] == record["kernel"]
            if record["runtime"].startswith("runsc"):
                assert "gvisor" in record["kernel"]
        if record["experiment"] == "boundary":
            assert all(record[key] == value for key, value in json.loads(raw["stdout"]).items())
        if record["experiment"] == "lifecycle":
            expected_reason = "timeout" if record["case"] == "timeout" else "output_limit"
            assert raw["stop_reason"] == expected_reason == record["stop_reason"]
            if record["case"] == "output":
                assert len(raw["stdout"].encode()) + len(raw["stderr"].encode()) <= 8192
        if record["experiment"] != "performance":
            continue
        actual = json.loads(raw["stdout"])
        assert actual["correct"] and record["correct"]
        assert actual["mode"] == record["mode"]
        assert actual["phases"] == record["phases"]
        assert record["wall_s"] == raw["wall_s"] and raw["wall_s"] > 0
        if record["mode"] in ("csv", "full"):
            assert actual["csv_answer"] == {"rows": 100_000,
                                            "revenue_cents_by_region": expected_revenue}
        if record["mode"] in ("matrix", "full"):
            assert actual["matrix"] == {"size": 768, "repetitions": 30,
                                         "sum": float(2 * 768 ** 3)}
        if not record["warmup"]:
            groups[record["mode"], record["runtime"]].append(record)
    assert len(groups) == 5 * len(runtimes)
    assert all(len(group) == repeats for group in groups.values())
    warmups = [r for r in records if r["experiment"] == "performance" and r["warmup"]]
    assert len(warmups) == 5 * len(runtimes)
    assert all(sum(r["mode"] == mode and r["runtime"] == runtime for r in warmups) == 1
               for mode, runtime in groups)
    for mode in ("startup", "import", "csv", "matrix", "full"):
        for repetition in range(repeats):
            order = [r["runtime"] for r in records if r["experiment"] == "performance"
                     and not r["warmup"] and r["mode"] == mode and r["repetition"] == repetition]
            assert order == (runtimes if repetition % 2 == 0 else list(reversed(runtimes)))
    boundary = [r for r in records if r["experiment"] == "boundary"]
    lifecycle = [r for r in records if r["experiment"] == "lifecycle"]
    assert len(boundary) == 6 * len(runtimes) and all(r["passed"] for r in boundary)
    assert len(lifecycle) == 2 * len(runtimes) and all(r["passed"] for r in lifecycle)
    for runtime in runtimes:
        assert Counter(r["case"] for r in boundary if r["runtime"] == runtime) == {
            "token": 2, "write": 2, "network": 2}
        for case, key in (("token", "token_present"), ("write", "write_succeeded"),
                          ("network", "connected")):
            chosen = [r for r in boundary if r["runtime"] == runtime and r["case"] == case]
            assert {r["permission_enabled"] for r in chosen} == {True, False}
            assert all(r[key] == r["permission_enabled"] for r in chosen)
    receiver = next(r for r in records if r["experiment"] == "receiver_check")
    assert receiver["passed"] and sorted(receiver["received_messages"]) == sorted(receiver["expected_messages"])
    with (output / "summary.csv").open(newline="") as stream:
        summary = list(csv.DictReader(stream))
    assert len(summary) == completion["summary_rows"]
    expected_metrics = {"startup": {"wall_s"}, "import": {"wall_s", "import_s"},
                        "csv": {"wall_s", "import_s", "csv_s"},
                        "matrix": {"wall_s", "import_s", "matrix_s"},
                        "full": {"wall_s", "import_s", "csv_s", "matrix_s"}}
    expected_keys = {(mode, runtime, metric) for runtime in runtimes
                     for mode, metrics in expected_metrics.items() for metric in metrics}
    assert {(row["mode"], row["runtime"], row["metric"]) for row in summary} == expected_keys
    for row in summary:
        group = groups[row["mode"], row["runtime"]]
        metric = row["metric"]
        values = [r["wall_s"] if metric == "wall_s" else r["phases"][metric] for r in group]
        assert int(row["n"]) == repeats == int(row["correct"])
        for key, expected in (("median_s", statistics.median(values)),
                              ("min_s", min(values)), ("max_s", max(values))):
            assert math.isclose(float(row[key]), expected, rel_tol=0, abs_tol=1e-12)
    result = {"verified": True, "formal_performance_records": repeats * len(groups),
              "warmup_records": 5 * len(runtimes), "boundary_checks": len(boundary),
              "lifecycle_checks": len(lifecycle), "summary_rows": len(summary),
              "source_hashes_verified": len(meta["source_sha256"]),
              "raw_evidence_checked": sum("raw" in r for r in records)}
    (output / "verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    verify(parser.parse_args().output)
