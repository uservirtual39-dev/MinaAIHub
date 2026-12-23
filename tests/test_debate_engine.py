import unittest
from unittest.mock import patch
from minaaihub import debate_engine as e

def fake_model(model, prompt, **kwargs):
    return {"model": model, "answer": "DECISION: B" if model == e.STAGES[-1][1] else "Synthetic analysis"}

class DebateTests(unittest.TestCase):
    @patch("minaaihub.debate_engine.request", side_effect=fake_model)
    def test_three_roles(self, call):
        result = e.debate("Compare options", consent=True)
        self.assertEqual(result["calls"], 3)
        self.assertEqual(result["status"], "advisory_only")
        self.assertFalse(result["independent_evidence"])
        self.assertEqual([x["role"] for x in result["stages"]], ["proposer", "critic", "judge"])
        self.assertEqual(len({x["model"] for x in result["stages"]}), 3)
        self.assertIn("PRIOR proposer", call.call_args_list[1].args[1])
        self.assertIn("PRIOR critic", call.call_args_list[2].args[1])
        self.assertEqual(result["final"], "DECISION: B")
        self.assertTrue(all(c.kwargs["max_tokens"] == 1024 for c in call.call_args_list))
    @patch("minaaihub.debate_engine.request")
    def test_consent_and_bounds(self, call):
        for task, consent in [("test", False), ("", True), ("x"*1801, True)]:
            with self.assertRaises(ValueError):
                e.debate(task, consent=consent)
        call.assert_not_called()
    @patch("minaaihub.debate_engine.request", side_effect=RuntimeError("Groq completion HTTP 429; category=provider_json_error"))
    def test_stop_on_rate_limit(self, call):
        with self.assertRaisesRegex(RuntimeError, "proposer: HTTP 429"):
            e.debate("test", consent=True)
        self.assertEqual(call.call_count, 1)
    @patch("minaaihub.debate_engine.request")
    def test_stop_on_critic_failure(self, call):
        call.side_effect = [{"model":e.STAGES[0][1], "answer":"A"}, RuntimeError("private response")]
        with self.assertRaisesRegex(RuntimeError, "critic: provider or configuration error"):
            e.debate("test", consent=True)
        self.assertEqual(call.call_count, 2)
    @patch("minaaihub.debate_engine.request", return_value={"model":"unexpected", "answer":"x"})
    def test_model_identity(self, call):
        with self.assertRaisesRegex(RuntimeError, "unexpected model"):
            e.debate("test", consent=True)
    def test_bound_prior(self):
        self.assertEqual(e.bounded("small"), "small")
        self.assertTrue(e.bounded("x"*3000).endswith("[Prior response truncated]"))
        self.assertLess(len(e.bounded("x"*3000)), 1500)
    @patch("minaaihub.debate_engine.request", side_effect=fake_model)
    def test_smoke(self, call):
        self.assertEqual(e.smoke(), 0)
    @patch("minaaihub.debate_engine.request")
    def test_wrong_decision(self, call):
        call.side_effect = lambda model, prompt, **kwargs: {"model":model, "answer":"DECISION: A"}
        self.assertEqual(e.smoke(), 1)
    @patch.dict("os.environ", {"GITHUB_ACTIONS":"true"})
    @patch("minaaihub.debate_engine.request")
    def test_public_ci_blocks_task(self, call):
        self.assertEqual(e.main(["run", "--task-file", "anything", "--send-to-groq"]), 1)
        call.assert_not_called()
