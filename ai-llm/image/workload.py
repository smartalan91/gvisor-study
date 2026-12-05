"""Fixed agent-like tools. Each invocation emits exactly one JSON record."""
import json
import sys
import time
from pathlib import Path


def execute(mode):
    phases = {}
    correct = True
    details = {}
    if mode != "startup":
        start = time.perf_counter()
        import numpy as np
        import pandas as pd
        phases["import_s"] = time.perf_counter() - start
        details["versions"] = {"numpy": np.__version__, "pandas": pd.__version__}
    if mode in ("csv", "full"):
        start = time.perf_counter()
        data = pd.read_csv("/app/sales.csv")
        data["revenue_cents"] = data.quantity * data.price_cents
        totals = data.groupby("region").revenue_cents.sum()
        answer = {"rows": len(data), "revenue_cents_by_region":
                  {str(int(k)): int(v) for k, v in totals.items()}}
        phases["csv_s"] = time.perf_counter() - start
        correct &= answer == json.loads(Path("/app/expected.json").read_text())
        details["csv_answer"] = answer
    if mode in ("matrix", "full"):
        size, repetitions = 768, 30
        a = np.ones((size, size), dtype=np.float64)
        b = np.full((size, size), 2.0, dtype=np.float64)
        start = time.perf_counter()
        for _ in range(repetitions):
            product = a @ b
        phases["matrix_s"] = time.perf_counter() - start
        correct &= bool(np.allclose(product, 2.0 * size, rtol=0, atol=1e-9))
        details["matrix"] = {"size": size, "repetitions": repetitions,
                             "sum": float(product.sum())}
    return {"mode": mode, "correct": bool(correct), "phases": phases, **details}


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode not in ("startup", "import", "csv", "matrix", "full"):
        raise SystemExit("unknown workload")
    result = execute(mode)
    print(json.dumps(result, sort_keys=True))
    raise SystemExit(0 if result["correct"] else 2)
