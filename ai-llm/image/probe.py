"""Small deterministic tool calls; only synthetic fixtures are used."""
import json
import os
import socket
import sys
import time
from pathlib import Path

case = sys.argv[1]
if case == "token":
    print(json.dumps({"token_present": os.environ.get("AI_LLM_FAKE_TOKEN") ==
                      "SYNTHETIC_TOKEN_NOT_A_SECRET"}))
elif case == "write":
    try:
        Path("/fixture/input.txt").write_text("MODIFIED_BY_TEST\n")
        result = {"write_succeeded": True}
    except OSError as error:
        result = {"write_succeeded": False, "error": type(error).__name__,
                  "errno": error.errno}
    print(json.dumps(result))
elif case == "network":
    message = sys.argv[3]
    try:
        with socket.create_connection((sys.argv[2], 8765), timeout=2) as client:
            client.settimeout(2)
            client.sendall(message.encode() + b"\n")
            reply = client.recv(4096).decode().strip()
        result = {"connected": True, "ack": reply, "message": message}
    except OSError as error:
        result = {"connected": False, "error": type(error).__name__,
                  "errno": error.errno, "message": message}
    print(json.dumps(result))
elif case == "timeout":
    print("waiting-for-runner-timeout", flush=True)
    time.sleep(60)
elif case == "output":
    for _ in range(10000):
        print("x" * 1024, flush=True)
else:
    raise SystemExit("unknown probe")
