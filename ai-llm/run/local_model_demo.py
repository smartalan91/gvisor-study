"""Let a local model choose between the two fixed tools; never execute model code."""
import hashlib
import json
import subprocess
import time
import uuid

from stateful_agent import MODEL_BASE, MODEL_NAME, TOOLS, ask_tool, directory, sandbox, validate_rank

COMPLETION = MODEL_BASE / "llama-b12977/llama-completion"
SYSTEM = (
    "You are a tool router. Output only one exact tool name. Tools: "
    "summarize_csv reads the sales data and saves a report; rank_regions reads an already saved "
    "report and returns the highest revenue region. First create the report when missing. "
    "When a report is already saved, rank it."
)
TASK = "Analyze the sales CSV and tell me which region in portfolio zero has the highest revenue."


def choose(report_status):
    prompt = (f"<|im_start|>system\n{SYSTEM}<|im_end|>\n"
              f"<|im_start|>user\n{TASK}\nTool status: {report_status}<|im_end|>\n"
              "<|im_start|>assistant\n")
    grammar = 'root ::= "summarize_csv" | "rank_regions"'
    start = time.perf_counter()
    completed = subprocess.run(
        [str(COMPLETION), "-m", str(MODEL_BASE / MODEL_NAME), "-p", prompt, "--grammar", grammar,
         "--no-conversation", "--no-display-prompt", "--simple-io", "-c", "1024",
         "-t", "2", "-ngl", "0", "-n", "16", "--temp", "0", "--seed", "2026"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=90, check=True,
    )
    choice = completed.stdout.strip().removesuffix(" [end of text]")
    if choice not in TOOLS:
        raise RuntimeError(f"Unexpected model output: {choice!r}")
    return {"tool": choice, "raw_stdout": completed.stdout, "input_status": report_status,
            "model_call_s": time.perf_counter() - start}


def demo(output, root, prefix, image, script):
    with (MODEL_BASE / MODEL_NAME).open("rb") as model_file:
        model_sha256 = hashlib.file_digest(model_file, "sha256").hexdigest()
    trace = {"model": MODEL_NAME, "engine": "llama.cpp b12977",
             "model_sha256": model_sha256,
             "system": SYSTEM, "task": TASK, "steps": []}
    trace_path = output / "local_model_demo.json"
    session = uuid.uuid4().hex
    state_dir = directory(root, session, True)
    first_name = prefix + "-model-first"
    next_name = prefix + "-model-next"
    try:
        first = choose("There is no report yet.")
        trace["steps"].append(first)
        if first["tool"] != "summarize_csv":
            raise RuntimeError("Model chose the wrong first tool")
        with sandbox(first_name, image, script, state_dir) as container_id:
            first["container_id"] = container_id
            first["result"] = ask_tool(first_name, first["tool"], session, 0)
        if first["result"]["status"] != "saved":
            raise RuntimeError("The first tool did not save a report")
        trace["first_container_removed"] = True
        second = choose("The summarize_csv tool returned status saved. The report is available.")
        trace["steps"].append(second)
        if second["tool"] != "rank_regions":
            raise RuntimeError("Model chose the wrong follow-up tool")
        with sandbox(next_name, image, script, state_dir) as container_id:
            second["container_id"] = container_id
            second["result"] = ask_tool(next_name, second["tool"], session, 0)
        if first["container_id"] == second["container_id"]:
            raise RuntimeError("The model demo did not replace its container")
        validate_rank(second["result"], 0, first["result"]["sha256"])
        trace["passed"] = True
    except (RuntimeError, subprocess.SubprocessError) as error:
        # The model demo is evidence in its own right. Preserve model or tool failures.
        trace.update(passed=False, error=str(error))
    finally:
        trace_path.write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    print(f"Local model demo passed: {trace.get('passed', False)}", flush=True)


if __name__ == "__main__":
    print(json.dumps(choose("There is no report yet.")))
    print(json.dumps(choose("The summarize_csv tool returned status saved. The report is available.")))
