#!/usr/bin/env python3
"""Step 1: diagnose a financial-agent trace using Codex + gpt-6.1-sol."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time
from urllib.parse import urlparse
import uuid

ROOT = Path(__file__).resolve().parent
DEFAULT_RUN = ROOT.parent / "FrontierFinance-DCF/batches/20261202-three-models-45-runs/runs/gpt-6.1-sol-acuity-r1"
DEFAULT_RUBRIC = ROOT.parent / "FrontierFinance-DCF/rubrics/dcf_rubric.csv"
MODEL = "gpt-6.1-sol"


def dump(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare_inputs(run: Path, output: Path, task: Path | None, rubric: Path | None, extra_sources=()):
    """Snapshot visible evidence, deliberately excluding earlier reviews and reasoning fields."""
    import openpyxl

    if not (run / "summary.json").is_file():
        raise ValueError("Run must have summary.json; snapshot an ended run, not an active one")
    input_dir = output / "input"
    input_dir.mkdir()
    (input_dir / "turns").mkdir()
    (input_dir / "artifacts").mkdir()
    (input_dir / "artifact_views").mkdir()
    index = {}
    files = []

    def register(source_id, path, text_path=None, origin=None):
        view = text_path or path
        index[source_id] = {"path": str(path.relative_to(input_dir)),
                            "evidence_text_path": str(view.relative_to(input_dir))}
        files.append({"source_id": source_id, "path": str(path.relative_to(input_dir)),
                      "origin": str(origin) if origin else None,
                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})

    prompt = task or run / "workspace/TASK.md"
    shutil.copy2(prompt, input_dir / "task.md")
    register("task:prompt", input_dir / "task.md", origin=prompt)
    if rubric:
        shutil.copy2(rubric, input_dir / "rubric.csv")
        register("rubric:dcf", input_dir / "rubric.csv", origin=rubric)
    dump(input_dir / "run_summary.json", load(run / "summary.json"))
    register("run:summary", input_dir / "run_summary.json", origin=run / "summary.json")
    config = load(run / "config.json") if (run / "config.json").exists() else {}
    # Keep only diagnostic configuration; authentication is never part of the snapshot.
    dump(input_dir / "run_config.json", {k: config[k] for k in
         ("model", "task", "max_turns", "max_seconds", "harness") if k in config})
    register("run:config", input_dir / "run_config.json")

    turns = defaultdict(list)
    event_count = 0
    for number, line in enumerate((run / "events.jsonl").read_text().splitlines(), 1):
        try:
            event = json.loads(line)
        except ValueError as exc:
            raise ValueError(f"Invalid event JSON at line {number}") from exc
        event_count += 1
        if "turn" not in event:
            continue
        turn = event["turn"]
        if event["kind"] == "response":
            result = event["response"]
            message = result["choices"][0]["message"]
            # Internal reasoning/audio/etc. are not necessary evidence for behavior diagnosis.
            turns[turn].append({"kind": "assistant", "time": event["time"],
                               "content": message.get("content"),
                               "tool_calls": message.get("tool_calls") or [],
                               "usage": result.get("usage", {})})
        elif event["kind"] in ("command", "tool_result", "api_error"):
            turns[turn].append(event)
    if not turns:
        raise ValueError("No model turns found in events.jsonl")
    combined = []
    for turn, events in sorted(turns.items()):
        chunks = [f"TURN {turn}\n"]
        for event in events:
            kind = event["kind"]
            if kind == "assistant":
                chunks.append("ASSISTANT\n" + (event["content"] or "") + "\n")
                for call in event["tool_calls"]:
                    chunks.append("TOOL CALL\n" + json.dumps(call, ensure_ascii=False, indent=2) + "\n")
                chunks.append("USAGE\n" + json.dumps(event["usage"]) + "\n")
            elif kind == "command":
                chunks.append("COMMAND\n" + event["command"] + "\n")
            elif kind == "tool_result":
                chunks.append("TOOL RESULT\n" + event["output"] + "\n")
            else:
                chunks.append("API ERROR\n" + event.get("error", "") + "\n")
        path = input_dir / "turns" / f"turn_{turn:04d}.txt"
        path.write_text("\n".join(chunks), encoding="utf-8")
        register(f"turn:{turn}", path)
        combined.append(path.read_text())
    (input_dir / "trajectory.txt").write_text("\n\n".join(combined), encoding="utf-8")

    submitted = run / "submitted"
    artifacts = sorted(submitted.rglob("*")) if submitted.exists() else []
    # Build code is an original artifact, not the previous assistant's review.
    artifacts += sorted((run / "workspace").glob("*.py"))
    artifacts += sorted((run / "workspace/work").glob("*.py"))
    artifacts += [Path(p).resolve() for p in extra_sources]
    seen = set()
    for source in artifacts:
        if not source.is_file() or source.resolve() in seen:
            continue
        seen.add(source.resolve())
        if source.is_relative_to(submitted):
            relative = Path("submitted") / source.relative_to(submitted)
        elif source.is_relative_to(run / "workspace"):
            relative = Path("workspace") / source.relative_to(run / "workspace")
        else:
            relative = Path("extra") / (hashlib.sha256(str(source).encode()).hexdigest()[:8] + "-" + source.name)
        target = input_dir / "artifacts" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if source.suffix.lower() == ".xlsx":
            workbook = openpyxl.load_workbook(source, data_only=False, read_only=False)
            cached = openpyxl.load_workbook(source, data_only=True, read_only=False)
            lines = [f"WORKBOOK {relative}; cached values may be absent or stale. No recalculation has been performed."]
            for sheet in workbook:
                lines.append(f"SHEET {sheet.title}: rows={sheet.max_row} columns={sheet.max_column}")
                for row in sheet:
                    for cell in row:
                        if cell.value is None:
                            continue
                        record = {"cell": f"{sheet.title}!{cell.coordinate}", "value": cell.value}
                        if cell.data_type == "f":
                            record["cached_value"] = cached[sheet.title][cell.coordinate].value
                        if cell.comment:
                            record["comment"] = cell.comment.text
                        lines.append(json.dumps(record, ensure_ascii=False, default=str))
            workbook.close()
            cached.close()
            view = input_dir / "artifact_views" / (str(relative).replace("/", "__") + ".txt")
            view.write_text("\n".join(lines) + "\n", encoding="utf-8")
            register("artifact:" + str(relative), target, view, source)
        else:
            # Only text artifacts and xlsx are supported in the first-stage evidence reader.
            try:
                target.read_text(encoding="utf-8")
            except (UnicodeError, OSError):
                target.unlink()
                continue
            register("artifact:" + str(relative), target, origin=source)
    dump(input_dir / "evidence_index.json", index)
    manifest = {"schema_version": "1.0", "case_id": run.name, "original_run": str(run),
                "prepared_at": datetime.now(timezone.utc).isoformat(),
                "turn_count": len(turns), "source_event_count": event_count,
                "internal_reasoning_included": False, "prior_reviews_included": False,
                "files": files}
    dump(input_dir / "manifest.json", manifest)
    return input_dir, manifest


def build_command(codex, output, input_dir, model, base_url):
    return [codex, "--no-daemon", "--ask-for-approval", "never", "exec",
            "--ignore-user-config", "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only", "--cd", str(input_dir), "--model", model,
            "--json", "--color", "never", "--output-schema", str(ROOT / "analysis.schema.json"),
            "--output-last-message", str(output / "analysis.raw.json"),
            "-c", 'model_provider="flywheel"',
            "-c", 'model_providers.flywheel.name="Flywheel model service"',
            "-c", "model_providers.flywheel.base_url=" + json.dumps(base_url),
            "-c", 'model_providers.flywheel.env_key="OPENAI_API_KEY"',
            "-c", 'model_providers.flywheel.wire_api="responses"',
            "-c", "model_providers.flywheel.requires_openai_auth=false",
            "-c", 'shell_environment_policy.exclude=["OPENAI_API_KEY"]', "-"]


def validate_analysis(data, input_dir, case_id):
    import jsonschema

    jsonschema.Draft202012Validator(load(ROOT / "analysis.schema.json")).validate(data)
    if data["case_id"] != case_id:
        raise ValueError("Analysis case_id does not match input")
    index = load(input_dir / "evidence_index.json")
    identifiers = set()
    for finding in data["findings"]:
        if finding["id"] in identifiers:
            raise ValueError("Duplicate finding ID: " + finding["id"])
        identifiers.add(finding["id"])
        for evidence in finding["evidence"]:
            source = index.get(evidence["source_id"])
            if not source:
                raise ValueError("Unknown evidence source: " + evidence["source_id"])
            text = (input_dir / source["evidence_text_path"]).read_text(encoding="utf-8")
            quote = evidence["quote"]
            if quote not in text and " ".join(quote.split()) not in " ".join(text.split()):
                raise ValueError(f"Evidence quote not found: {finding['id']} / {evidence['source_id']}")


def write_report(data, output):
    lines = [f"案例：{data['case_id']}", "管线第一步：失败诊断与正确行为", "",
             data["summary"], "", "执行结果：" + data["execution_outcome"], ""]
    for f in data["findings"]:
        lines += [f"{f['id']} [{f['severity']}/{f['confidence']}] {f['title']}",
                  "实际行为：" + f["observed_behavior"], "根因：" + f["root_cause"], "后果：" + f["consequence"]]
        for e in f["evidence"]:
            lines += [f"证据 {e['source_id']} @ {e['location']}：{e['quote']}", "说明：" + e["explanation"]]
        lines += ["正确行为："] + ["- " + x for x in f["correct_behavior"]]
        for c in f["acceptance_checks"]:
            lines += ["验收：" + c["name"], "操作：" + c["procedure"], "通过条件：" + c["pass_condition"]]
        lines += ["训练能力：" + "；".join(f["skills_to_train"]), ""]
    lines += ["正确工作流："] + [f"{s['step']}. {s['action']}\n验收：{s['validation']}" for s in data["corrected_workflow"]]
    lines += ["", "后续造题学习目标："] + ["- " + x for x in data["learning_objectives"]]
    lines += ["", "局限："] + ["- " + x for x in data["limitations"]]
    (output / "report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--task", type=Path)
    parser.add_argument("--rubric", type=Path, default=DEFAULT_RUBRIC)
    parser.add_argument("--source", type=Path, action="append", default=[], help="Additional original source file; repeatable")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", "http://10.98.36.138:53996/v1"))
    parser.add_argument("--codex", default="codex")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--prepare-only", action="store_true", help="Snapshot inputs and command, without calling Codex")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if not args.prepare_only and not os.getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY first")
    run = args.run_dir.resolve()
    output = args.output_dir.resolve() if args.output_dir else ROOT / "outputs/step1" / (
        run.name + "-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    output.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()
    status = {"status": "preparing", "model": args.model, "base_url": args.base_url,
              "run_dir": str(run), "output_dir": str(output), "step": 1}
    dump(output / "status.json", status)
    print("OUTPUT_DIR=" + str(output), flush=True)
    try:
        input_dir, manifest = prepare_inputs(run, output, args.task, args.rubric, args.source)
        prompt = (ROOT / "prompts/step1_diagnose.txt").read_text().replace(
            "{{INPUT_DIRECTORY}}", str(input_dir)).replace("{{CASE_ID}}", manifest["case_id"])
        (output / "prompt.txt").write_text(prompt, encoding="utf-8")
        command = build_command(args.codex, output, input_dir, args.model, args.base_url)
        dump(output / "command.json", command)
        if args.prepare_only:
            status["status"] = "prepared"
            return 0
        codex_home = output / "codex_home"
        codex_home.mkdir()
        env = os.environ.copy()
        env["CODEX_HOME"] = str(codex_home)
        host = urlparse(args.base_url).hostname
        if host:
            for name in ("NO_PROXY", "no_proxy"):
                env[name] = ",".join(filter(None, [env.get(name, ""), host]))
        status["status"] = "running"
        dump(output / "status.json", status)
        with (output / "codex.events.jsonl").open("w") as stdout, (output / "codex.stderr.log").open("w") as stderr:
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr,
                                       env=env, text=True, start_new_session=True)
            try:
                process.communicate(prompt, timeout=args.timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                raise TimeoutError(f"Codex exceeded {args.timeout} seconds")
        status["return_code"] = process.returncode
        if process.returncode:
            raise RuntimeError("Codex failed; inspect codex.stderr.log and codex.events.jsonl")
        data = load(output / "analysis.raw.json")
        validate_analysis(data, input_dir, manifest["case_id"])
        dump(output / "analysis.json", data)
        write_report(data, output)
        status["status"] = "completed"
        status["findings"] = len(data["findings"])
        print(f"Validated {len(data['findings'])} findings. Result: {output / 'analysis.json'}", flush=True)
        return 0
    except Exception as exc:
        status.update(status="failed", error=str(exc))
        print("ERROR: " + str(exc), file=sys.stderr)
        return 1
    finally:
        status["elapsed_seconds"] = round(time.monotonic() - start, 2)
        dump(output / "status.json", status)


if __name__ == "__main__":
    sys.exit(main())
