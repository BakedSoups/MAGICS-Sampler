import json
import unittest

import run_experiment_claude as backend


def result(text, model="claude-sonnet-5-5", structured=None, subtype="success"):
    data = dict(subtype=subtype, is_error=subtype != "success", result=text, uuid="u1", session_id="s1",
                usage=dict(input_tokens=1, output_tokens=2), modelUsage={model: dict(canonicalModel=model)}, total_cost_usd=0.0)
    if structured is not None:
        data["structured_output"] = structured
    return json.dumps(data)


CASE = dict(id="random_forest/age_10", task="language_detection", prompt="how does random forest work? explain like im 10")
CFG = dict(judge_model="sonnet", max_output_tokens=4096)


class ClaudeBackendTests(unittest.TestCase):
    def test_parse_result_success_and_response_record(self):
        data = backend.parse_result(result("Think of a forest as a committee."), "", 0)
        record = backend.response_record("k", "sonnet", CASE, 1, data)
        self.assertEqual(record["resolved_model"], "claude-sonnet-5-5")
        self.assertEqual(record["response"], "Think of a forest as a committee.")
        self.assertEqual(record["usage"]["usage"]["output_tokens"], 2)

    def test_parse_result_flags_quota_and_auth_as_unavailable(self):
        with self.assertRaises(backend.ClaudeUnavailable):
            backend.parse_result("Not logged in · Please run /login", "", 1)
        with self.assertRaises(backend.ClaudeUnavailable):
            backend.parse_result(result("You have hit your usage limit", subtype="error_during_execution"), "", 0)
        with self.assertRaises(RuntimeError):
            backend.parse_result("garbage", "boom", 2)

    def test_empty_response_rejected(self):
        with self.assertRaises(ValueError):
            backend.response_record("k", "sonnet", CASE, 1, backend.parse_result(result("   "), "", 0))

    def test_judge_retries_invalid_evidence_then_accepts(self):
        answer = "Think of a forest as a committee. Each tree votes."
        bad = dict(metaphor_or_analogy=True, idiom=False, metaphor_evidence=["a committee of trees"], idiom_evidence=[], rationale="paraphrased")
        good = dict(metaphor_or_analogy=True, idiom=False, metaphor_evidence=["Think of a forest as a committee."], idiom_evidence=[], rationale="analogy")
        calls = []

        def fake(model, system_prompt, user_text, max_output_tokens, cwd, schema=None):
            calls.append(json.loads(user_text))
            return json.loads(result("{}", structured=bad if len(calls) == 1 else good))

        data, judgment = backend.judge_response(CFG, CASE, answer, "/tmp", call=fake)
        self.assertEqual(judgment, good)
        self.assertEqual(len(calls), 2)
        self.assertIn("correction", calls[1])
        self.assertEqual(calls[0]["task"], "language_detection")

    def test_judge_gives_up_after_three_invalid(self):
        bad = dict(metaphor_or_analogy=True, idiom=False, metaphor_evidence=["not in answer"], idiom_evidence=[], rationale="x")

        def fake(*args, **kwargs):
            return json.loads(result("{}", structured=bad))

        with self.assertRaises(ValueError):
            backend.judge_response(CFG, CASE, "Plain answer.", "/tmp", call=fake)

    def test_command_shape_is_unprimed(self):
        backend.CLAUDE_BIN = backend.CLAUDE_BIN or "claude"
        cmd = backend.build_command("sonnet", "", "prompt?", schema=backend.JUDGE_SCHEMAS["language_detection"])
        self.assertEqual(cmd[-1], "prompt?")
        for flag in ("--tools", "--strict-mcp-config", "--setting-sources", "--exclude-dynamic-system-prompt-sections", "--no-session-persistence", "--json-schema"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--system-prompt") + 1], "")
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "2")  # structured output needs a tool turn
        plain = backend.build_command("sonnet", "", "prompt?")
        self.assertEqual(plain[plain.index("--max-turns") + 1], "1")
        self.assertNotIn("--json-schema", plain)


if __name__ == "__main__":
    unittest.main()
