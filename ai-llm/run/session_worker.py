"""Fixed CSV tool protocol. Inputs are request numbers, never code or shell commands."""
import json
import subprocess
import sys
import time

sys.path.insert(0, "/app")
from workload import execute


def main():
    mode = sys.argv[1]
    if mode not in {"child", "resident"}:
        raise SystemExit("expected child or resident")
    for line in sys.stdin:
        request = int(line)
        start = time.perf_counter()
        if mode == "child":
            child = subprocess.run(
                [sys.executable, "/app/workload.py", "csv"], check=True,
                stdout=subprocess.PIPE, text=True, timeout=30,
            )
            result = json.loads(child.stdout)
        else:
            result = execute("csv")
        result["request"] = request
        result["dispatch_s"] = time.perf_counter() - start
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
