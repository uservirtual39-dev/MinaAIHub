# Cloud control plane MVP

The existing `CLOUDFLARE_API_TOKEN` authenticated Workers AI metadata, not necessarily
Workers deployment or D1 administration. The read-only Cloudflare permissions
preflight reports HTTP statuses for Workers scripts, account subdomain and D1
database metadata, without printing account details. HTTP 200 confirms read access,
not write authorization. Use the existing credential first; create a separate scoped
deployment token only if necessary. No billing changes are performed.

## What the MVP provides

- One active manager label (ChatGPT primary or Gemini standby) with atomic epoch change
  in the private D1 store. Handoff is owner-only, explicit, not automatic.
- Signed Slack app_mention requests, fixed owner and channel allowlist, timestamp check,
  event-ID deduplication, no bot-originated commands or arbitrary commands.
- Owner-created private D1 checkpoint notes (20 records, 1000 characters per note).
- Bounded Instinct mention test; delivery is not proof of Instinct reply.
- Explicit Gemini synthetic arithmetic inference test, allowed only when Gemini
  is active and free-plan attestation is configured. Fixed 3.1 Flash-Lite model,
  max 128 output tokens, no paid fallback, no automatic retries, no private task input.
- Three test requests per provider per UTC day at most, reserved atomically before
  sending. This is a local safety cap, not provider quota verification.
- No real worker task dispatch, no model-driven execution, no automatic continuation
  of chat history, no prompt forwarding, no Gmail. The prior Python orchestrator
  remains the reference for comprehensive task/job state. This MVP does not yet
  integrate its full task lifecycle or store worker receipts. Epoch reservations
  permit already claimed test requests to finish after manager handoff.

## Deployment (optional, reviewed)

Only if the owner authorizes use of an existing Workers Free account and no paid
activation is required. D1 free limits apply separately. Do not enable billing.
Create a dedicated Slack app for this project, with bot scopes `chat:write` and
`app_mentions:read`; invite it to the one authorized channel. Disable multi-workspace
distribution. After deployment, configure Event Subscriptions request URL as the
Worker URL plus `/slack/events`, subscribe to `app_mention` and reinstall if requested.

GitHub repository Actions secrets (values never committed or printed):
- CLOUDFLARE_ACCOUNT_ID (existing)
- CLOUDFLARE_API_TOKEN (existing; separate CLOUDFLARE_DEPLOY_TOKEN only if required)
- SLACK_BOT_TOKEN, SLACK_SIGNING_SECRET, SLACK_CHANNEL_ID, SLACK_OWNER_ID, INSTINCT_USER_ID
- Gemini_API_KEY (existing; optional for synthetic test)

Actions variables: HUB_FREE_DEPLOY_APPROVED=yes only after confirmation of Workers
Free and approval to create the two project-specific resources. GEMINI_FREE_CONFIRMED=yes
only after confirmation of free Gemini project entitlement. Missing configuration
blocks all cloud mutation before any resource is created. There is no paid upgrade path.

Use workflow Deploy MinaAIHub cloud MVP on main or a reviewed edit to
`checks/cloud-deploy-request.txt`. It creates/reuses only `minaaihub-private-state`
and deploys `minaaihub-control`. An existing account workers.dev subdomain is required.
Deployment uses the official API and the existing credentials; no software installation
on the user's PC. If it fails mid-deployment, inspect sanitized status before retry.
The public health endpoint returns fixed labels only; never use it as proof of Slack
or D1 correctness. The workflow avoids printing the account URL, IDs and response bodies.

In Slack, invoke the app with:
- @MinaAIHub status
- @MinaAIHub save checkpoint1 example non-sensitive note
- @MinaAIHub show checkpoint1
- @MinaAIHub handoff gemini
- @MinaAIHub test-gemini
- @MinaAIHub test-instinct
- @MinaAIHub handoff chatgpt

Do not use private data in a Slack channel with other members; the show command
posts in that same channel. The Worker does not read channel history. Instinct
result must be checked independently. Other worker adapters are not enabled.

Official references:
- https://developers.cloudflare.com/d1/platform/pricing/
- https://developers.cloudflare.com/workers/configuration/multipart-upload-metadata/
- https://developers.cloudflare.com/workers/platform/infrastructure-as-code/
- https://docs.slack.dev/authentication/verifying-requests-from-slack/
- https://ai.google.dev/gemini-api/docs/pricing


## Smart router (v1)

Owner-only Slack commands, in the configured channel:

- `@MinaAIHub route job1 بحث مصادر` — deterministic bilingual plan; no provider calls.
- `@MinaAIHub calc job2 multiply 19 23` — bounded integer arithmetic, no AI.
- `@MinaAIHub work job3 translate-en public مرحبا` — explicitly public/non-sensitive text only; optional Workers AI binding `AI` and `CF_AI_FREE_CONFIRMED=yes` on Workers Free. One fixed Llama 3.1 8B call with 256 output tokens max, at most 3 attempts per UTC day. Never enables billing, retries or fallback. Do not submit secrets or private data.
- `@MinaAIHub router-status` — count and configured AI availability.

The private D1 table is lazily initialized only for authenticated owner events.
It reserves jobs atomically, checks the manager epoch, caches deterministic results
and AI results by ID/fingerprint, rejects conflicting IDs, and leaves ambiguous or
failed dispatches non-retryable. At most 100 cache rows; this is intentionally a
small bounded MVP, not an unbounded service. There is no automated pruning yet.
The planner proposes a single worker (or manager review on ambiguous/mixed work).
Provider routes other than bounded Cloudflare AI are recommendations only, not
automatic dispatch. No secret or private API input is written to this public repository.
The output cap is a proposed budget, not an estimate of actual billed tokens.
The optional AI binding and attestation must be configured independently in the
Dashboard; existing API deployment workflow does not automatically enable them.
