"""Offline state machine for one manager, many workers, and explicit handoff.

No provider API calls, credentials, external sends, or execution of model output.
Use only synthetic data in public CI; a production store must be private.
"""
import json
import re
import sqlite3
from contextlib import contextmanager

MANAGERS = ("chatgpt", "gemini")
WORKERS = {
    "instinct": "execution",
    "groq": "analysis",
    "openrouter": "analysis",
    "mistral": "review",
    "tavily": "research",
    "firecrawl": "extraction",
    "huggingface": "data",
    "kaggle": "compute",
}
MAX_JOBS = 8
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")


class StateError(ValueError):
    """Rejected state transition; no user payload in the error."""


def identifier(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise StateError("invalid opaque identifier")
    return value


class Orchestrator:
    """One active manager per store. Epoch fences all manager mutations.

    Caller must authenticate manager and owner identities separately before any
    real deployment. The labels accepted here are not authentication tokens.
    """

    def __init__(self, database=":memory:"):
        self.db = sqlite3.connect(database, isolation_level=None, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS manager (
                singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                name TEXT NOT NULL CHECK (name IN ('chatgpt', 'gemini')),
                epoch INTEGER NOT NULL CHECK (epoch >= 1)
            );
            INSERT OR IGNORE INTO manager VALUES (1, 'chatgpt', 1);
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY, objective_ref TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('open','completed')),
                final_ref TEXT,
                CHECK ((status = 'completed') = (final_ref IS NOT NULL))
            );
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                task_id TEXT NOT NULL REFERENCES tasks(id),
                worker TEXT NOT NULL,
                input_ref TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('queued','in_flight','succeeded','failed')),
                result_ref TEXT,
                CHECK ((status = 'succeeded') = (result_ref IS NOT NULL))
            );
        """)

    def close(self):
        self.db.close()

    @contextmanager
    def _write(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def manager(self):
        row = self.db.execute("SELECT name, epoch FROM manager WHERE singleton=1").fetchone()
        return dict(row)

    def _require_manager(self, name, epoch):
        active = self.manager()
        if type(epoch) is not int or name != active["name"] or epoch != active["epoch"]:
            raise StateError("inactive or stale manager")

    def _open_task(self, task_id):
        row = self.db.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not row or row["status"] != "open":
            raise StateError("task not open")

    def _job(self, job_id):
        row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise StateError("job not found")
        return dict(row)

    def handoff(self, *, expected_epoch, new_manager):
        """Owner-only operation at the future authenticated boundary.

        The previous manager immediately loses authority; existing job states
        are unchanged. No automatic failover and no replay of in-flight work.
        """
        if new_manager not in MANAGERS or type(expected_epoch) is not int:
            raise StateError("invalid handoff")
        with self._write():
            active = self.manager()
            if active["epoch"] != expected_epoch or active["name"] == new_manager:
                raise StateError("stale or redundant handoff")
            self.db.execute("UPDATE manager SET name=?, epoch=epoch+1 WHERE singleton=1", (new_manager,))
            return self.manager()

    def create_task(self, manager, epoch, task_id, objective_ref):
        identifier(task_id)
        identifier(objective_ref)
        with self._write():
            self._require_manager(manager, epoch)
            row = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row:
                if row["objective_ref"] != objective_ref:
                    raise StateError("task id conflict")
                return dict(row)
            self.db.execute("INSERT INTO tasks VALUES (?, ?, 'open', NULL)", (task_id, objective_ref))
            return dict(self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone())

    def delegate(self, manager, epoch, task_id, job_id, worker, input_ref):
        """Record an allowlisted worker assignment; never sends the request."""
        for value in (task_id, job_id, input_ref):
            identifier(value)
        if worker not in WORKERS:
            raise StateError("unknown worker")
        with self._write():
            self._require_manager(manager, epoch)
            self._open_task(task_id)
            row = self.db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if row:
                if (row["task_id"], row["worker"], row["input_ref"]) != (task_id, worker, input_ref):
                    raise StateError("job id conflict")
                return dict(row)
            count = self.db.execute("SELECT count(*) FROM jobs WHERE task_id=?", (task_id,)).fetchone()[0]
            if count >= MAX_JOBS:
                raise StateError("task assignment limit reached")
            self.db.execute("INSERT INTO jobs VALUES (?, ?, ?, ?, 'queued', NULL)",
                            (job_id, task_id, worker, input_ref))
            return self._job(job_id)

    def claim_simulated(self, manager, epoch, job_id):
        """Mark a simulated dispatch only. Real dispatch requires a separate gate."""
        with self._write():
            self._require_manager(manager, epoch)
            row = self._job(identifier(job_id))
            self._open_task(row["task_id"])
            if row["status"] != "queued":
                raise StateError("job already claimed or terminal")
            self.db.execute("UPDATE jobs SET status='in_flight' WHERE id=?", (job_id,))
            return self._job(job_id)

    def record_simulated_outcome(self, manager, epoch, job_id, *, result_ref=None, failed=False):
        """Accept a synthetic outcome once; no worker authenticity implied."""
        if type(failed) is not bool or (failed and result_ref is not None):
            raise StateError("invalid outcome")
        if not failed:
            identifier(result_ref)
        status = "failed" if failed else "succeeded"
        with self._write():
            self._require_manager(manager, epoch)
            row = self._job(identifier(job_id))
            if row["status"] == status and row["result_ref"] == result_ref:
                return row
            self._open_task(row["task_id"])
            if row["status"] != "in_flight":
                raise StateError("job was not in flight")
            self.db.execute("UPDATE jobs SET status=?, result_ref=? WHERE id=?", (status, result_ref, job_id))
            return self._job(job_id)

    def complete(self, manager, epoch, task_id, final_ref):
        identifier(final_ref)
        with self._write():
            self._require_manager(manager, epoch)
            self._open_task(identifier(task_id))
            jobs = self.db.execute("SELECT status FROM jobs WHERE task_id=?", (task_id,)).fetchall()
            if any(row["status"] != "succeeded" for row in jobs):
                raise StateError("worker work not successfully resolved")
            self.db.execute("UPDATE tasks SET status='completed', final_ref=? WHERE id=?", (final_ref, task_id))

    def snapshot(self, task_id):
        """Private checkpoint metadata; never log real snapshots in public CI."""
        identifier(task_id)
        self.db.execute("BEGIN")
        try:
            task = self.db.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not task:
                raise StateError("task not found")
            jobs = self.db.execute("SELECT * FROM jobs WHERE task_id=? ORDER BY id", (task_id,)).fetchall()
            return {"manager": self.manager(), "task": dict(task), "jobs": [dict(x) for x in jobs]}
        finally:
            self.db.execute("ROLLBACK")


def synthetic_smoke():
    engine = Orchestrator()
    try:
        engine.create_task("chatgpt", 1, "example", "synthetic_objective")
        engine.delegate("chatgpt", 1, "example", "job1", "tavily", "synthetic_input")
        engine.claim_simulated("chatgpt", 1, "job1")
        engine.record_simulated_outcome("chatgpt", 1, "job1", result_ref="synthetic_evidence")
        engine.delegate("chatgpt", 1, "example", "job2", "instinct", "synthetic_execution")
        engine.claim_simulated("chatgpt", 1, "job2")
        engine.handoff(expected_epoch=1, new_manager="gemini")
        stale_rejected = False
        try:
            engine.complete("chatgpt", 1, "example", "synthetic_final")
        except StateError:
            stale_rejected = True
        if not stale_rejected:
            raise AssertionError("stale manager retained authority")
        engine.record_simulated_outcome("gemini", 2, "job2", result_ref="synthetic_receipt")
        engine.complete("gemini", 2, "example", "synthetic_final")
        checkpoint = engine.snapshot("example")
        return {"mode": "synthetic_only", "active_manager": checkpoint["manager"]["name"],
                "epoch": checkpoint["manager"]["epoch"], "tasks_completed": 1,
                "jobs_succeeded": sum(j["status"] == "succeeded" for j in checkpoint["jobs"]),
                "stale_manager_rejected": stale_rejected, "external_calls": 0}
    finally:
        engine.close()


if __name__ == "__main__":
    print(json.dumps(synthetic_smoke(), sort_keys=True))
