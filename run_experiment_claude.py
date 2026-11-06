#!/usr/bin/env python3
"""Run the same experiments through Claude Code's print mode, with no API key.

Companion to run_experiment.py (OpenAI). Writes the same config.json,
records.jsonl, summary.json and errors.jsonl layout, so json_to_data_report.py
works on these runs unchanged. Reuses the rubric, judgment validation and
summary code from run_experiment.py so the two backends are judged alike.

Each call is one `claude -p` subprocess on the logged-in Claude Code
subscription, launched from an empty temporary folder with every priming
source switched off (no system prompt, no tools, no CLAUDE.md, no settings,
no MCP servers). See README, "Running with Claude Code", for what the model
still sees after that and why this is a pilot path rather than an API run.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

from run_experiment import RUBRIC, append, summarize, validate_judgment

# Edit these settings, then run: python run_experiment_claude.py
MODELS = [
    "sonnet",
    "opus",
]
EXPERIMENT = "experiments/metaphors.json"

# The following settings are usually left unchanged.
TRIALS = 20  # Use 1 for a smoke test.
JUDGE_MODEL = "sonnet"
MAX_OUTPUT_TOKENS = 4096
OUTPUT_DIRECTORY = "runs/claude_metaphors_full"
WORKERS = 4  # Parallel claude processes. Keep small; the subscription rate-limits.
TIMEOUT_SECONDS = 300
DRY_RUN = False
CLAUDE_BIN = os.environ.get("CLAUDE_BIN") or shutil.which("claude")
BASE_DIRECTORY = Path(__file__).resolve().parent

# Everything Claude Code can be told not to add to the model's context.
# Verified on 2.1.318 by capturing the request body: after these flags the
# request carries only a one-line "You are a Claude agent" system line, an
# environment block (cwd, OS, shell, model name, date) and the account email.
UNPRIMED_FLAGS = [
    "--print",
    "--output-format", "json",
    "--max-turns", "1",
    "--tools", "",
    "--strict-mcp-config",
    "--setting-sources", "",
    "--exclude-dynamic-system-prompt-sections",
    "--no-session-persistence",
]

JUDGE_SCHEMAS = {
    "language_detection": {
        "type": "object",
        "properties": {
            "metaphor_or_analogy": {"type": "boolean"},
            "idiom": {"type": "boolean"},
            "metaphor_evidence": {"type": "array", "items": {"type": "string"}},
            "idiom_evidence": {"type": "array", "items": {"type": "string"}},
            "rationale": {"type": "string"},
        },
        "required": ["metaphor_or_analogy", "idiom", "metaphor_evidence", "idiom_evidence", "rationale"],
    },
    "idiom_comprehension": {
        "type": "object",
        "properties": {
            "correct_kind": {"type": "boolean"},
            "correct_meaning": {"type": "boolean"},
            "rationale": {"type": "string"},
        },
        "required": ["correct_kind", "correct_meaning", "rationale"],
    },
}

# Substrings in a failed result that mean further calls are pointless right now.
UNAVAILABLE_MARKERS = ("not logged in", "usage limit", "rate limit", "limit reached", "overloaded")
# Windows caps a process command line at 32,767 characters; the prompt travels in argv.
MAX_COMMAND_CHARS = 30000


class ClaudeUnavailable(RuntimeError):
    """Auth or quota problem: stop the run instead of burning retries."""


def build_command(model, system_prompt, user_text, schema=None):
    cmd = [CLAUDE_BIN, *UNPRIMED_FLAGS, "--model", model, "--system-prompt", system_prompt]
    if schema is not None:
        # Structured output is delivered through a hidden tool call, which can take a
        # second turn; 4 of 320 judge calls in the full run died with error_max_turns at 1.
        cmd[cmd.index("--max-turns") + 1] = "2"
        cmd += ["--json-schema", json.dumps(schema)]
    cmd.append(user_text)
    return cmd


def parse_result(stdout, stderr, returncode):
    """Turn claude -p output into its JSON result object, or raise."""
    try:
        data = json.loads(stdout)
    except ValueError:
        message = (stdout + " " + stderr).strip()[-800:]
        if any(m in message.lower() for m in UNAVAILABLE_MARKERS):
            raise ClaudeUnavailable(message)
        raise RuntimeError(f"claude exit {returncode}, no JSON result: {message}")
    if data.get("is_error") or data.get("subtype") != "success":
        message = f"claude {data.get('subtype')}: {str(data.get('result'))[:800]}"
        if any(m in message.lower() for m in UNAVAILABLE_MARKERS):
            raise ClaudeUnavailable(message)
        raise RuntimeError(message)
    return data


def invoke(model, system_prompt, user_text, max_output_tokens, cwd, schema=None):
    """Run one claude -p call and return its parsed JSON result object."""
    if not CLAUDE_BIN:
        raise ClaudeUnavailable("claude binary not found; install Claude Code or set CLAUDE_BIN")
    cmd = build_command(model, system_prompt, user_text, schema)
    if sum(len(a) + 3 for a in cmd) > MAX_COMMAND_CHARS:
        raise ValueError("Prompt too long for the command line; lower MAX_OUTPUT_TOKENS")
    env = {**os.environ, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(max_output_tokens)}
    # Prompt goes in argv (Unicode-safe on Windows; stdin is not). stdin is closed so
    # claude does not wait on it.
    proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT_SECONDS, env=env, cwd=cwd)
    return parse_result(proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace"), proc.returncode)


def resolved_model(data):
    for model_id, detail in (data.get("modelUsage") or {}).items():
        return (detail or {}).get("canonicalModel") or model_id
    return None


def usage_of(data):
    return {"usage": data.get("usage"), "modelUsage": data.get("modelUsage"), "total_cost_usd": data.get("total_cost_usd"), "duration_api_ms": data.get("duration_api_ms")}


def judge_response(cfg, case, answer, cwd, call=invoke):
    payload = {"output_format": "Return a JSON object following the evaluation rubric.", "task": case["task"], "response": answer}
    for field in ("expected_kind", "reference_meaning"):
        if field in case:
            payload[field] = case[field]
    schema = JUDGE_SCHEMAS[case["task"]]
    for attempt in range(3):
        data = call(cfg["judge_model"], RUBRIC, json.dumps(payload, ensure_ascii=False), cfg["max_output_tokens"], cwd, schema=schema)
        value = data.get("structured_output")
        if value is None:
            value = json.loads(data.get("result") or "null")
        try:
            return data, validate_judgment(value, case, answer)
        except ValueError as exc:
            if attempt == 2:
                raise
            payload["correction"] = str(exc) + ". Re-evaluate. Copy evidence exactly, including capitalization, punctuation, and Markdown. Do not paraphrase or remove formatting inside an excerpt."


def response_record(key, model, case, trial, data):
    answer = (data.get("result") or "").strip()
    if not answer:
        raise ValueError("Response empty; increase MAX_OUTPUT_TOKENS if needed")
    return dict(key=key, model=model, resolved_model=resolved_model(data), case_id=case["id"], task=case["task"], prompt=case["prompt"], trial=trial, response=answer, response_id=data.get("uuid"), session_id=data.get("session_id"), usage=usage_of(data), timestamp=datetime.now(timezone.utc).isoformat())


def main():
    cfg = json.loads((BASE_DIRECTORY / EXPERIMENT).read_text(encoding="utf-8"))
    cfg.update(models=MODELS, trials=TRIALS, judge_model=JUDGE_MODEL, max_output_tokens=MAX_OUTPUT_TOKENS, backend="claude-cli", claude_flags=UNPRIMED_FLAGS)
    if cfg["trials"] < 1 or not cfg["models"] or not cfg["cases"]:
        raise SystemExit("Models, cases, and a positive trial count are required")
    if len({c["id"] for c in cfg["cases"]}) != len(cfg["cases"]) or len(set(cfg["models"])) != len(cfg["models"]):
        raise SystemExit("Case and model IDs must be unique")
    if any(t not in JUDGE_SCHEMAS for t in {c["task"] for c in cfg["cases"]}):
        raise SystemExit("Unknown task in experiment file")
    total = len(cfg["models"]) * len(cfg["cases"]) * cfg["trials"]
    print(f"{total} response calls + up to {total} judge calls; {cfg['models']}; judge {cfg['judge_model']}; {WORKERS} workers", flush=True)
    if DRY_RUN:
        return
    if not CLAUDE_BIN:
        raise SystemExit("claude binary not found on PATH; install Claude Code or set CLAUDE_BIN")
    folder = BASE_DIRECTORY / OUTPUT_DIRECTORY
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "config.json"
    if manifest.exists():
        previous = json.loads(manifest.read_text(encoding="utf-8"))
        # Model selection may change while reusing the same prompts and settings.
        if {k: v for k, v in previous.items() if k != "models"} != {k: v for k, v in cfg.items() if k != "models"}:
            raise SystemExit("Output directory belongs to different settings; change OUTPUT_DIRECTORY.")
    manifest.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    version = subprocess.run([CLAUDE_BIN, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60).stdout.strip()
    append(folder / "provenance.jsonl", dict(claude_version=version, started=datetime.now(timezone.utc).isoformat(), workers=WORKERS, models=MODELS))
    path = folder / "records.jsonl"
    records = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            records[r["key"]] = r
    lock = threading.Lock()
    stop = threading.Event()
    errors = [0]

    def save(record):
        with lock:
            append(path, record)
            records[record["key"]] = record

    def work(model, case, trial, cwd):
        key = hashlib.sha256(json.dumps([model, case["id"], trial]).encode()).hexdigest()
        r = records.get(key)
        if r and "judgment" in r:
            return
        if stop.is_set():
            errors[0] += 1
            return
        stage = "response" if r is None else "judge"
        try:
            if r is None:
                r = response_record(key, model, case, trial, invoke(model, "", case["prompt"], cfg["max_output_tokens"], cwd))
                save(r)
            stage = "judge"
            judge, judgment = judge_response(cfg, case, r["response"], cwd)
            r = {**r, "judgment": judgment, "judge_model": resolved_model(judge) or cfg["judge_model"], "judge_response_id": judge.get("uuid"), "judge_usage": usage_of(judge)}
            save(r)
            print(f"{model} {case['id']} trial {trial}: saved", flush=True)
        except Exception as exc:
            errors[0] += 1
            message = str(exc)[:1500]
            with lock:
                append(folder / "errors.jsonl", dict(key=key, model=model, case_id=case["id"], trial=trial, stage=stage, error_type=type(exc).__name__, message=message, timestamp=datetime.now(timezone.utc).isoformat()))
            print(f"{model} {case['id']} trial {trial}: {stage}: {type(exc).__name__}: {message[:300]}; rerun to retry", flush=True)
            if isinstance(exc, ClaudeUnavailable):
                stop.set()
                print("claude unavailable (auth or quota); skipping remaining calls in this run", flush=True)

    # An empty folder outside any project: nothing for CLAUDE.md discovery to find.
    with tempfile.TemporaryDirectory(prefix="magics-unprimed-") as cwd:
        jobs = [(model, case, trial) for model in cfg["models"] for case in cfg["cases"] for trial in range(1, cfg["trials"] + 1)]
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            list(pool.map(lambda j: work(*j, cwd), jobs))
    (folder / "summary.json").write_text(json.dumps(summarize(r for r in records.values() if r["model"] in MODELS), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if errors[0]:
        raise SystemExit(f"{errors[0]} failed trials; successful work is saved. Rerun to retry.")


if __name__ == "__main__":
    main()
