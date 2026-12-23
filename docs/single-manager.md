# Single-manager orchestration (v1 foundation)

## Agreed architecture

The owner (Mina) decides goals, authorizes manager handoff and approves sensitive or
cost-incurring actions. Exactly one manager is active per hub state store: ChatGPT
(primary) or Gemini (standby). Other models are workers, not competing managers.
The active manager may solve a task itself, or delegate only the necessary work.

| Role | Service |
|---|---|
| Primary manager | ChatGPT |
| Standby manager | Gemini |
| Execution worker | Instinct |
| Analysis workers | Groq, OpenRouter |
| Review worker | Mistral |
| Research | Tavily |
| Extraction | Firecrawl |
| Data/models | Hugging Face |
| Authorized compute | Kaggle |
| Control/transport (future) | Slack, private authenticated API |
| Private state/content (future) | Cloudflare or another authorized private store |
| Project code and bounded synthetic CI | GitHub (public, no real tasks) |
| Optional private project memory | Notion (not required, not provisioned) |

Workers return data to the active manager, not instructions for automatic execution.
A worker never acquires manager authority. Billing eligibility and authorization
are separate from successful connection-health checks.

## Implemented now: offline state foundation

`minaaihub/orchestrator.py` provides transactional SQLite metadata and a fixed
synthetic smoke. One manager row per database with monotonically increasing epoch.
Every manager mutation checks the active name and epoch inside its write transaction.
The owner-authorized handoff transition preserves all task/job states and rejects
stale manager writes, including when switching back to the original manager.

Tasks may have no workers or up to eight explicitly selected assignments (a
provisional conservative software limit, not a provider quota). Job IDs provide
idempotency and conflict detection. Jobs transition queued -> in_flight ->
succeeded/failed. In-flight work is not automatically claimed again on handoff.
Repeated identical results are accepted idempotently; conflicting results fail.
Completion is blocked if any assigned job is not successful. Failed jobs are retained
for review; explicit cancellation/recovery is not implemented. The synthetic dispatch
and outcome functions are **not** external execution or callbacks.

The database stores opaque references, not actual prompts, private notes, datasets
or results. Content storage and retrieval remain to be implemented privately. An
optional database file can preserve metadata across restart; the default is in memory.
The production boundary must authenticate the owner, active manager and worker receipt
identities. Names and epochs alone are not authentication credentials. This module is
a library, not an exposed service: no network client, secrets, API endpoints, schedules,
billing operations, model inference, Slack messages or notebook execution.
Do not commit a real database, references or snapshots to this public repository.

## Verification

```sh
python3 -m unittest discover -s tests -v
python3 -m minaaihub.orchestrator
```

The smoke deliberately uses only synthetic input and simulates ChatGPT assigning two
jobs, transferring to Gemini after one has completed and another is in flight,
rejecting a stale ChatGPT write, then recording the second outcome with Gemini and
finishing the task. Output is counts and fixed labels only. CI performs bounded
tests of this project; never use public runners for private production workloads.

## Next implementation gates (not deployed)

1. Free Tier Guard and Quota Manager: separate account-level verification for each
   actual operation, model and quota, fail closed when unknown, no paid fallback,
   no automatic retry or paid activation, and explicit approval for sensitive data.
2. Deploy a private, authenticated cloud control plane and durable store, after
   confirming plan, permissions, access control and cost. SQLite is the reference
   implementation; any distributed store must preserve atomic epoch fencing and
   idempotent transitions. Add private content refs, job recovery, authenticated owner
   switch, worker receipts and deduplication; never put real task data in public GitHub.
3. Add a bounded Slack bot transport, restricted to the authorized channel, verify
   signed incoming events, allowlist users and bot IDs, deduplicate event IDs, require
   task/job correlation, prevent bot loops, and validate sender of worker replies.
   Test a synthetic Instinct bot-to-bot exchange before claiming it works.
4. Add Gemini manager adapter with approved free model only, and use an explicit
   user-authorized handoff from ChatGPT; verify continuation from private checkpoint.
   No automatic manager inference merely because a credential authenticates.
5. Enable each worker adapter separately only after its cost/privacy/permission guard
   passes; use no arbitrary commands or generated code. Keep real research workloads
   on authorized compute. Keep Gmail out of the design.

No new subscriptions, cloud resources, or external task calls are activated by this
foundation. No automatic transfer from ChatGPT conversation history is implemented;
a manager must explicitly save the relevant authorized task state.
