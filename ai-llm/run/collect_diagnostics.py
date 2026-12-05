"""Save relevant runtime failure excerpts, without copying unrelated host data."""
from pathlib import Path
import json

root = Path(__file__).resolve().parents[1]
output = root / "results/2026-12-06-preflight"
logs = Path("/var/lib/gvisor-ai-llm/logs")
needles = ("seccomp", "EBUSY", "busy", "memory", "panic", "fatal", "failed")
excerpts = {}
for path in sorted(logs.glob("*.boot.txt")):
    lines = path.read_text(errors="replace").splitlines()
    chosen = [line for line in lines if any(word in line.lower() for word in needles)]
    excerpts[path.name] = chosen
(output / "runsc_debug_excerpts.json").write_text(json.dumps(excerpts, indent=2))
for path, lines in excerpts.items():
    print(path)
    for line in lines[-15:]:
        print(line[:500])
