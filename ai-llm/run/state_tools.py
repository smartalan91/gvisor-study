"""Two fixed tools invoked inside a network-disabled sandbox."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, "/app")
from workload import execute

STATE = Path("/state/summary.json")


def summarize(session, portfolio):
    report = execute("csv")
    if not report["correct"]:
        raise RuntimeError("Input CSV did not match the expected result")
    revenue = report["csv_answer"]["revenue_cents_by_region"]
    state = {
        "schema": 1, "session": session, "portfolio": portfolio,
        "region_revenue_cents": {k: v for k, v in revenue.items() if int(k) % 2 == portfolio},
    }
    data = (json.dumps(state, sort_keys=True) + "\n").encode()
    staging = STATE.with_suffix(".tmp")
    staging.write_bytes(data)
    staging.replace(STATE)
    return {"status": "saved", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def rank(session, portfolio):
    try:
        data = STATE.read_bytes()
    except FileNotFoundError:
        return {"status": "state_missing"}
    state = json.loads(data)
    expected_keys = {"schema", "session", "portfolio", "region_revenue_cents"}
    if (not isinstance(state, dict) or state.keys() != expected_keys or state["schema"] != 1 or
            state["session"] != session or state["portfolio"] != portfolio):
        return {"status": "state_mismatch"}
    revenue = state["region_revenue_cents"]
    if (not isinstance(revenue, dict) or set(revenue) != {str(i) for i in range(portfolio, 4, 2)} or
            any(type(value) is not int or value < 0 for value in revenue.values())):
        return {"status": "state_mismatch"}
    winner = max(revenue, key=revenue.get)
    return {"status": "ok", "region": int(winner), "revenue_cents": revenue[winner],
            "sha256": hashlib.sha256(data).hexdigest()}


if __name__ == "__main__":
    tool, session, portfolio = sys.argv[1:]
    tasks = {"summarize_csv": summarize, "rank_regions": rank}
    if portfolio not in {"0", "1"}:
        raise SystemExit("unknown portfolio")
    print(json.dumps(tasks[tool](session, int(portfolio))))
