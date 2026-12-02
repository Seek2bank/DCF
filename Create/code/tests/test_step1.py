import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from openpyxl import Workbook
from openpyxl.comments import Comment

from step1_diagnose import main, prepare_inputs, validate_analysis


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.run = self.root / "case"
        (self.run / "workspace").mkdir(parents=True)
        (self.run / "submitted").mkdir()
        (self.run / "grading").mkdir()
        (self.run / "workspace/TASK.md").write_text("Forecast FY2026 from FY2025.")
        (self.run / "grading/review.txt").write_text("PRIOR_REVIEW_MUST_NOT_LEAK")
        (self.run / "summary.json").write_text(json.dumps({"status": "completed", "turns": 1}))
        events = [
            {"kind": "response", "turn": 1, "time": "2026-12-02T00:00:00+00:00", "response": {
                "choices": [{"message": {"role": "assistant", "content": "Inspect workbook",
                    "reasoning": "INTERNAL_REASONING_MUST_NOT_LEAK", "tool_calls": []}}]}},
            {"kind": "command", "turn": 1, "time": "2026-12-02T00:00:01+00:00", "command": "print('formula check')"},
            {"kind": "tool_result", "turn": 1, "time": "2026-12-02T00:00:02+00:00",
             "output": json.dumps({"exit_code": 0, "output": "formula check passed"})},
        ]
        (self.run / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
        workbook = Workbook()
        workbook.active.title = "DCF"
        workbook.active["A1"] = "FY2025"
        workbook.active["B2"] = "=1+2"
        workbook.active["B2"].comment = Comment("Inspect actual formula", "test")
        workbook.save(self.run / "submitted/model.xlsx")
        self.output = self.root / "out"
        self.output.mkdir()
        self.input, _ = prepare_inputs(self.run, self.output, None, None)

    def example(self):
        return {
            "schema_version": "1.0", "case_id": "case", "summary": "诊断", "execution_outcome": "已提交",
            "findings": [{"id": "F1", "category": "verification", "severity": "major", "confidence": "high",
                "title": "缺少验证", "observed_behavior": "只输出检查结果", "root_cause": "缺少结果比较",
                "consequence": "无法证明正确性", "evidence": [{"source_id": "turn:1", "location": "工具结果",
                    "quote": "formula check passed", "explanation": "只是消息"}],
                "correct_behavior": ["核验实际公式输出"], "acceptance_checks": [{"name": "重算", "procedure": "重算B2", "pass_condition": "结果为3"}],
                "skills_to_train": ["结果核验"]}],
            "corrected_workflow": [{"step": 1, "action": "读实际公式", "validation": "有可核对数值"}],
            "learning_objectives": ["区分验证日志和验证证据"], "limitations": [], "ready_for_question_generation": True,
        }

    def test_snapshot_keeps_visible_evidence_without_reasoning_or_previous_review(self):
        text = (self.input / "trajectory.txt").read_text()
        self.assertIn("formula check passed", text)
        self.assertNotIn("INTERNAL_REASONING_MUST_NOT_LEAK", text)
        self.assertNotIn("PRIOR_REVIEW_MUST_NOT_LEAK", "".join(p.read_text() for p in self.input.rglob("*.txt")))
        index = json.loads((self.input / "evidence_index.json").read_text())
        view = (self.input / index["artifact:submitted/model.xlsx"]["evidence_text_path"]).read_text()
        self.assertIn("=1+2", view)
        self.assertIn("Inspect actual formula", view)

    def test_accepts_evidence_anchored_to_real_trace(self):
        validate_analysis(self.example(), self.input, "case")

    def test_rejects_invented_evidence_source(self):
        data = self.example()
        data["findings"][0]["evidence"][0]["source_id"] = "turn:999"
        with self.assertRaisesRegex(ValueError, "Unknown evidence"):
            validate_analysis(data, self.input, "case")

    def test_rejects_fabricated_quote_in_real_source(self):
        data = self.example()
        data["findings"][0]["evidence"][0]["quote"] = "I verified everything perfectly"
        with self.assertRaisesRegex(ValueError, "quote not found"):
            validate_analysis(data, self.input, "case")

    def test_rejects_wrong_case_and_duplicate_findings(self):
        with self.assertRaisesRegex(ValueError, "case_id"):
            validate_analysis(self.example(), self.input, "different-case")
        data = self.example()
        data["findings"].append(copy.deepcopy(data["findings"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate finding"):
            validate_analysis(data, self.input, "case")

    def test_cli_publishes_only_a_valid_final_result(self):
        fixture = self.root / "fixture.json"
        fixture.write_text(json.dumps(self.example(), ensure_ascii=False))
        binary = self.root / "fake-codex"
        binary.write_text("#!/usr/bin/env python3\nimport sys,shutil\n"
                          "sys.stdin.read()\n"
                          f"shutil.copyfile({str(fixture)!r}, sys.argv[sys.argv.index('--output-last-message')+1])\n")
        binary.chmod(0o755)
        output = self.root / "integration-result"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), mock.patch.object(
            __import__("sys"), "argv", ["step1_diagnose.py", "--run-dir", str(self.run),
                "--codex", str(binary), "--output-dir", str(output)]):
            self.assertEqual(main(), 0)
        self.assertEqual(json.loads((output / "status.json").read_text())["status"], "completed")
        self.assertTrue((output / "analysis.json").exists())
        self.assertTrue((output / "report.txt").exists())
        self.assertNotIn("test-key", (output / "command.json").read_text())

    def test_failed_codex_does_not_publish_analysis(self):
        binary = self.root / "failed-codex"
        binary.write_text("#!/usr/bin/env python3\nimport sys\nsys.stdin.read()\nsys.exit(2)\n")
        binary.chmod(0o755)
        output = self.root / "failed-result"
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}), mock.patch.object(
            __import__("sys"), "argv", ["step1_diagnose.py", "--run-dir", str(self.run),
                "--codex", str(binary), "--output-dir", str(output)]):
            self.assertEqual(main(), 1)
        self.assertEqual(json.loads((output / "status.json").read_text())["status"], "failed")
        self.assertFalse((output / "analysis.json").exists())


if __name__ == "__main__":
    unittest.main()
