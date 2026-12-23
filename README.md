# MinaAIHub

A public, independent, minimal integration project for ChatGPT-guided development and research workflows. It does not reference or modify other repositories. GitHub-hosted Actions validate this project's software with bounded unit tests and synthetic smoke samples; they are not a general-purpose compute service or a way to circumvent provider quotas.

## Quick start
Python 3.10+; core tests have no external Python dependencies.
```sh
python3 -m unittest discover -s tests -v
python3 -m minaaihub smoke
```
CI returns a public JSON artifact, `public-python-smoke`, with count=5 and mean=6.

## Optional external adapters
Run locally or on a separately authorized research environment. Never log secrets or use private prompts/datasets in this public repository.
- Groq: set `GROQ_API_KEY` securely in the local environment, install `groq==1.7.0`, then choose a currently supported model from https://console.groq.com/docs/models and save a prompt outside the repo.
  `python3 -m minaaihub groq --model MODEL --prompt-file /path/to/prompt.txt`
- Kaggle: install the official CLI (`python3 -m pip install kaggle`); configure authentication per https://github.com/Kaggle/kaggle-cli. Use `python3 -m minaaihub kaggle-status --kernel owner/slug` and `python3 -m minaaihub kaggle-output --kernel owner/slug --output /private/path`.
- To prepare a private Kaggle notebook without running it: copy `examples/kaggle` to a private directory; rename metadata example to `kernel-metadata.json`, replace the placeholder ID with your own new kernel slug; inspect privacy settings, then use `kaggle kernels push -p /private/example --no-run`. Remove `--no-run` only after quota and execution approval. Kaggle has independent limits.

## GitHub settings (optional)
Add only dedicated, scoped secrets under Settings → Secrets and variables → Actions:
- `GROQ_API_KEY`. The public smoke uses the validated `openai/gpt-oss-120b` model. The local CLI accepts an explicit model argument.
- `KAGGLE_API_TOKEN`; optionally set repository variable `KAGGLE_KERNEL` to a public sample identifier, not a confidential name. The authentication test does not start a notebook, use GPU minutes, or print notebook metadata.
Manual workflow **Public integration smoke** checks one provider at a time using a fixed public prompt or a read-only Kaggle authentication check (and optional public sample status); no outputs are published other than success/failure. Do not use real private data. Rotate dedicated credentials and review all code changes, especially workflows. No secrets run on PRs. Keep main protected and restrict write access. Do not accept unreviewed code changes or run secret-bearing workflows from untrusted branches.

## Control from ChatGPT
1. Ask ChatGPT to read this README and relevant files in `skills/` with the GitHub connector.
2. Ask for a reviewed code change or test. Pushes changing the implementation/tests on main run CI. Read workflow job logs and artifacts with the connector.
3. Manual integrations require a workflow-dispatch capability or running the workflow on GitHub's Actions tab. If the connector cannot dispatch, report that limitation; do not claim completion.
4. External research jobs should run on an authorized compute environment (e.g. Kaggle), not on public GitHub Actions as unrelated general compute.

## Constraints
Standard GitHub-hosted public runners are free, but GitHub imposes time, concurrency, storage and acceptable-use restrictions. External API quotas and costs remain separate. All source, logs and artifacts here should be treated as public.
Official references:
- https://docs.github.com/en/actions/concepts/billing-and-usage
- https://docs.github.com/en/actions/reference/limits
- https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features
- https://github.com/Kaggle/kaggle-cli
- https://console.groq.com/docs/openai

The dedicated **Groq official SDK integration check** workflow can be requested by a reviewed main-branch edit to `checks/groq-auth.txt`; it uses only a fixed public prompt and logs only status. The Kaggle authentication check can likewise be requested by editing `checks/kaggle-auth.txt`. Neither marker accepts executable input.

## Verification
Unit tests exercise the local smoke and mocked provider calls. Live provider checks require user-configured credentials and are not proven by mocks. CI artifacts use 3-day retention.

## Skills engine (v1)
Twenty curated skills, including six adaptations from pinned MIT-licensed upstream documentation. See [provenance and unmodified reference snapshots](vendor/SOURCES.md). The engine uses deterministic English/Arabic keyword routing, selects up to two skills, and defaults to independent review. It does not launch tools, execute model responses, install upstream scripts, or run autonomous jobs.

```sh
python3 -m minaaihub.skill_engine list
python3 -m minaaihub.skill_engine route --task-file /private/task.txt
python3 -m minaaihub.skill_engine review --task-file /private/task.txt --send-to-groq
```
Review sends the entire task and selected short guidance to the validated Groq model; only send authorized non-sensitive content. Optional `--skill NAME` overrides routing (repeat at most twice). Arbitrary task CLI is disabled in public GitHub Actions. The live Groq workflow tests a fixed synthetic calculation and prints only a pass/fail status. No automatic retries, fallback providers or paid activation. The model output is advisory, not evidence of execution. Real Kaggle job execution remains a future phase. See the bounded debate engine below for multi-model review.

### Thinking and planning pack

- Brainstorming: generate alternatives, clarify intent (adapted from Superpowers).
- First principles: reconstruct solutions from fundamentals.
- Critical thinking: examine assumptions, evidence and counterarguments.
- Systems thinking: map dependencies and second-order impacts.
- Strategic planning: milestones, dependencies and priorities.
- Scenario planning: adverse/base/favorable futures and contingencies.
- Decision matrix: explicit criteria, weights and sensitivity.
- Premortem risk analysis: failure modes and safeguards.
- Research planning: reproducible design, comparison and validation.
- Hypothesis generation: competing falsifiable explanations.

Examples: `فكر معايا عاوز افكار` routes to brainstorming; `تخطيط استراتيجي وخارطة طريق` routes to strategic planning. Explicitly select two skills using `--skill brainstorming --skill critical-thinking` with the local review command. Routing is keyword-based, not semantic or multi-agent orchestration; an assistant may explicitly select skills for ambiguous tasks. No external provider is required to list, route, or validate prompts.

## AI Debate Engine (v1)

Three sequential Groq calls: GPT-OSS 20B proposes, Qwen 3.8 27B critiques, GPT-OSS 120B synthesizes. Each uses role-specific reviewed skills; later stages see bounded prior text and may disagree. No stage executes tools. Results are advisory, not verified facts or independent external evidence.

```sh
python3 -m minaaihub.debate_engine run --task-file /private/task.txt --send-to-groq
```

Only use authorized non-sensitive text. Explicit consent is required; arbitrary task files are blocked in public CI. Limit: 1800 task characters, three requests, at most 1024 generated tokens per request, 30-second SDK timeout, no automatic retries/fallbacks, stop on failure or 429. Prior model responses are truncated to 1400 characters when passed onward; original answers are returned locally. Free-plan quotas are provider/account specific; the engine never enables billing and cannot guarantee zero charges on a paid account. Confirm your Groq plan before use. The fixed public `smoke` verifies a synthetic budget choice and prints only model IDs and status, not model output. Request a live check with a reviewed edit to `checks/debate-auth.txt` on main.

## Cloud-only provider checks
Gemini and Mistral model-list authentication can be tested via a reviewed edit to `checks/provider-auth.txt`; no generation, billing activation, raw API responses, or secret values are printed. Successful authentication does not verify free inference or actual quota. See [cloud roadmap](docs/cloud-roadmap.md). The user has specified cloud-only operation; no local model setup is required.

## Connection Health Check

Nine-provider, opt-in authentication checks without generation, search, scraping or notebook execution. Use the Connection Health Check workflow on main or a reviewed edit to `checks/connection-health.txt`. Results are sanitized diagnostics, not free-plan verification. See [setup, status meanings and provider documentation](docs/connection-health.md).

## Single-manager orchestration

ChatGPT is the primary manager and Gemini is the standby; Groq, Instinct and other services are workers selected only when needed. The offline state machine enforces one active manager, explicit handoff, preserved task/job metadata and stale-manager fencing. The fixed synthetic smoke is `python3 -m minaaihub.orchestrator`. A private cloud runtime, authenticated manager switch, quota guard and live worker dispatch remain pending. See [architecture and implementation gates](docs/single-manager.md).

## Cloud control plane MVP (deployment optional)

See [cloud control plane](docs/cloud-control-plane.md) for a bounded Slack/D1 Worker, a read-only existing-token permissions preflight, and the explicit free-plan deployment workflow. Source and deterministic tests are public; live deployment and Slack configuration are separate actions. No production task content belongs in this repository.

## Smart router (v1)

Owner-authenticated Slack route, bounded arithmetic, result cache, and limited optional Cloudflare AI text work. No automatic external dispatch for other provider routes. See [commands and limits](docs/cloud-control-plane.md#smart-router-v1).
