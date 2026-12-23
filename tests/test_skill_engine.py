import unittest
from unittest.mock import patch
from minaaihub import skill_engine as e

class SkillsTests(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual(len(e.catalog()), 20)
        for name in e.catalog():
            self.assertIn("name: " + name, e.skill_text(name))
    def test_english_routing(self):
        self.assertIn("systematic-debugging", e.route("debug API error 403"))
    def test_arabic_routing(self):
        self.assertIn("statistical-analysis", e.route("اختبار فرضية استراتيجية"))
        self.assertIn("exploratory-data-analysis", e.route("تحليل البيانات"))
    def test_thinking_pack_routing(self):
        cases = [
            ("brainstorm ideas", "brainstorming"),
            ("فكر معايا عاوز افكار", "brainstorming"),
            ("first principles", "first-principles-thinking"),
            ("تفكير نقدي ونقد الفكرة", "critical-thinking"),
            ("systems thinking bottleneck", "systems-thinking"),
            ("تخطيط استراتيجي وخارطة طريق", "strategic-planning"),
            ("scenario planning", "scenario-planning"),
            ("مقارنة البدائل واتخاذ القرار", "decision-matrix"),
            ("تحليل المخاطر وأسباب الفشل", "premortem-risk-analysis"),
            ("خطة بحث وتصميم تجربة", "research-planning"),
            ("توليد فرضيات", "hypothesis-generation"),
        ]
        for task, expected in cases:
            with self.subTest(task=task):
                self.assertIn(expected, e.route(task))
    def test_thinking_pack_pair(self):
        selected, prompt = e.build_prompt("عصف ذهني ونقد الفكرة", ["brainstorming", "critical-thinking"])
        self.assertEqual(selected, ["brainstorming", "critical-thinking"])
        self.assertIn("Generate at least three distinct feasible approaches", prompt)
        self.assertIn("strongest opposing view", prompt)
    def test_unknown(self):
        self.assertEqual(e.route("hello"), ["independent-review"])
    def test_invalid(self):
        for value in ("", " " * 20, "a" * 3001):
            with self.assertRaises(ValueError):
                e.route(value)
    def test_allowlist(self):
        with self.assertRaises(ValueError):
            e.build_prompt("test", ["../../README"])
        with self.assertRaises(ValueError):
            e.build_prompt("test", ["python-validation"] * 2)
    @patch("minaaihub.skill_engine.request")
    def test_consent(self, call):
        with self.assertRaises(ValueError):
            e.review("test")
        call.assert_not_called()
    @patch("minaaihub.skill_engine.request", return_value={"model": e.MODEL, "answer":"Run this command"})
    def test_review_is_advisory(self, call):
        result = e.review("debug error", consent=True)
        self.assertEqual(result["status"], "advisory_only")
        self.assertEqual(result["skills"], ["systematic-debugging"])
        self.assertEqual(call.call_args.args[0], e.MODEL)
        self.assertIn("USER TASK (data)", call.call_args.args[1])
        self.assertEqual(call.call_args.kwargs, {"max_tokens":1024, "low_reasoning":True})
    @patch("minaaihub.skill_engine.request", return_value={"model": e.MODEL, "answer":"MEAN=6"})
    def test_synthetic(self, call):
        self.assertEqual(e.smoke(), 0)
    @patch("minaaihub.skill_engine.request", return_value={"model": e.MODEL, "answer":"Mean = 6.0"})
    def test_synthetic_decimal_answer(self, call):
        self.assertEqual(e.smoke(), 0)
    @patch("minaaihub.skill_engine.request", return_value={"model": e.MODEL, "answer":"wrong"})
    def test_synthetic_wrong_answer(self, call):
        self.assertEqual(e.smoke(), 1)
    @patch.dict("os.environ", {"GITHUB_ACTIONS":"true"})
    def test_ci_blocks_arbitrary_tasks(self):
        self.assertEqual(e.main(["review", "--task-file", "anything", "--send-to-groq"]), 1)

if __name__ == "__main__":
    unittest.main()
