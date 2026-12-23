import json
import tempfile
import unittest
from pathlib import Path

from minaaihub.orchestrator import MAX_JOBS, WORKERS, Orchestrator, StateError, synthetic_smoke


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.engine = Orchestrator()
        self.addCleanup(self.engine.close)
        self.engine.create_task("chatgpt", 1, "task1", "synthetic_goal")

    def assign(self, job_id="job1", worker="groq"):
        return self.engine.delegate("chatgpt", 1, "task1", job_id, worker, "synthetic_input")

    def test_only_one_manager(self):
        self.assertEqual(self.engine.manager(), {"name": "chatgpt", "epoch": 1})
        with self.assertRaises(StateError):
            self.engine.delegate("gemini", 1, "task1", "job1", "groq", "input")
        self.assertEqual(self.engine.snapshot("task1")["jobs"], [])

    def test_worker_roles_not_manager(self):
        self.assertEqual(set(WORKERS), {"instinct", "groq", "openrouter", "mistral",
                                        "tavily", "firecrawl", "huggingface", "kaggle"})
        with self.assertRaises(StateError):
            self.engine.handoff(expected_epoch=1, new_manager="groq")
        with self.assertRaises(StateError):
            self.assign(worker="gemini")

    def test_owner_handoff_fences_every_mutation(self):
        self.assign()
        self.engine.claim_simulated("chatgpt", 1, "job1")
        self.assertEqual(self.engine.handoff(expected_epoch=1, new_manager="gemini"),
                         {"name": "gemini", "epoch": 2})
        for operation in [
            lambda: self.engine.create_task("chatgpt", 1, "task2", "goal"),
            lambda: self.assign("job2"),
            lambda: self.engine.claim_simulated("chatgpt", 1, "job1"),
            lambda: self.engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="result"),
            lambda: self.engine.complete("chatgpt", 1, "task1", "final"),
            lambda: self.engine.handoff(expected_epoch=1, new_manager="chatgpt"),
        ]:
            with self.assertRaises(StateError):
                operation()
        self.engine.record_simulated_outcome("gemini", 2, "job1", result_ref="result")
        self.engine.complete("gemini", 2, "task1", "final")
        self.assertEqual(self.engine.snapshot("task1")["task"]["status"], "completed")

    def test_handoff_back_never_reuses_epoch(self):
        self.engine.handoff(expected_epoch=1, new_manager="gemini")
        self.engine.handoff(expected_epoch=2, new_manager="chatgpt")
        with self.assertRaises(StateError):
            self.assign()
        self.assertEqual(self.engine.manager()["epoch"], 3)
        self.engine.delegate("chatgpt", 3, "task1", "job1", "groq", "input")

    def test_idempotent_assignment_and_conflict(self):
        original = self.assign()
        self.assertEqual(original, self.assign())
        with self.assertRaises(StateError):
            self.assign(worker="tavily")
        self.assertEqual(len(self.engine.snapshot("task1")["jobs"]), 1)

    def test_task_id_conflict(self):
        self.assertEqual(self.engine.create_task("chatgpt", 1, "task1", "synthetic_goal")["id"], "task1")
        with self.assertRaises(StateError):
            self.engine.create_task("chatgpt", 1, "task1", "other_goal")

    def test_no_replay_after_handoff(self):
        self.assign()
        self.engine.claim_simulated("chatgpt", 1, "job1")
        self.engine.handoff(expected_epoch=1, new_manager="gemini")
        with self.assertRaises(StateError):
            self.engine.claim_simulated("gemini", 2, "job1")
        self.assertEqual(self.engine.snapshot("task1")["jobs"][0]["status"], "in_flight")

    def test_worker_outcomes_are_idempotent_and_immutable(self):
        self.assign()
        with self.assertRaises(StateError):
            self.engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="result")
        self.engine.claim_simulated("chatgpt", 1, "job1")
        result = self.engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="result")
        self.assertEqual(result, self.engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="result"))
        with self.assertRaises(StateError):
            self.engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="different")
        self.engine.complete("chatgpt", 1, "task1", "final")
        with self.assertRaises(StateError):
            self.assign("job2")

    def test_incomplete_and_failed_workers_block_completion(self):
        self.assign()
        with self.assertRaises(StateError):
            self.engine.complete("chatgpt", 1, "task1", "final")
        self.engine.claim_simulated("chatgpt", 1, "job1")
        self.engine.record_simulated_outcome("chatgpt", 1, "job1", failed=True)
        with self.assertRaises(StateError):
            self.engine.complete("chatgpt", 1, "task1", "final")

    def test_manager_only_task_needs_no_worker(self):
        self.engine.complete("chatgpt", 1, "task1", "final")
        self.assertEqual(self.engine.snapshot("task1")["jobs"], [])

    def test_bound_and_unknown_worker(self):
        with self.assertRaises(StateError):
            self.assign(worker="gmail")
        for i in range(MAX_JOBS):
            self.assign("job" + str(i))
        self.assign("job0")
        with self.assertRaises(StateError):
            self.assign("overflow")

    def test_reject_raw_payload_in_identifier(self):
        with self.assertRaises(StateError):
            self.engine.create_task("chatgpt", 1, "task2", "a private sentence")
        with self.assertRaises(StateError):
            self.engine.delegate("chatgpt", 1, "task1", "job1", "groq", "https://example.invalid")

    def test_persistence_and_fencing_across_connections(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.db"
            first = Orchestrator(path)
            second = Orchestrator(path)
            try:
                first.create_task("chatgpt", 1, "task", "goal")
                first.delegate("chatgpt", 1, "task", "job", "kaggle", "input")
                first.claim_simulated("chatgpt", 1, "job")
                second.handoff(expected_epoch=1, new_manager="gemini")
                with self.assertRaises(StateError):
                    first.delegate("chatgpt", 1, "task", "new", "groq", "input")
            finally:
                first.close()
                second.close()
            third = Orchestrator(path)
            try:
                self.assertEqual(third.manager(), {"name": "gemini", "epoch": 2})
                self.assertEqual(third.snapshot("task")["jobs"][0]["status"], "in_flight")
                third.record_simulated_outcome("gemini", 2, "job", result_ref="receipt")
                third.complete("gemini", 2, "task", "final")
            finally:
                third.close()

    def test_synthetic_smoke_public_summary_only(self):
        result = synthetic_smoke()
        self.assertEqual(result, {"mode": "synthetic_only", "active_manager": "gemini",
                                  "epoch": 2, "tasks_completed": 1, "jobs_succeeded": 2,
                                  "stale_manager_rejected": True, "external_calls": 0})
        self.assertNotIn("synthetic_objective", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
