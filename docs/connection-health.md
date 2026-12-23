# Connection Health Check

This diagnostic is opt-in and limited to the nine named integrations. It never enables
billing, sends prompts, executes models, starts notebooks, consumes search/scraping
credits, or checks Gmail. A valid credential is not proof of free inference or usable
compute quota. That remains a separate authorization and verification step.

## Run from the cloud

Use Actions → Connection Health Check → Run workflow on main, or request a reviewed
main-branch change to `checks/connection-health.txt` in ChatGPT. The marker is never
read as commands. No schedules, pull request triggers, or external task input.
The workflow runs offline tests first, then independently injects each service's
credential only into its own check step. Standard public GitHub-hosted runner,
five-minute limit, read-only repository permission, no result artifact needed.

Each check prints one `HEALTH` JSON line with provider, status, HTTP code (when known),
free_plan=not_verified and billable_operation=not_attempted. A successful workflow
means the diagnostic completed, not that every provider authenticated. All output
is public; no account details, balances, model lists, notebook names, raw errors or
credential values are deliberately printed. A missing secret means the configured
name was unavailable to that step, not necessarily that no credential exists elsewhere.

## Fixed registry and official documentation

| Provider | GitHub Actions secret(s) | Read-only probe |
|---|---|---|
| Cloudflare | CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID | [Workers AI model catalog](https://developers.cloudflare.com/api/ai/models/methods/list/); if ID absent, [user token verification](https://developers.cloudflare.com/fundamentals/api/get-started/token-formats/) only |
| Tavily | TAVILY_API_KEY | [GET /usage](https://docs.tavily.com/documentation/api-reference/endpoint/usage) |
| OpenRouter | OPENROUTER_API_KEY | [GET /api/v1/key](https://openrouter.ai/docs/api-reference/limits) |
| Firecrawl | FIRECRAWL_API_KEY | [GET /v2/team/credit-usage](https://docs.firecrawl.dev/api-reference/endpoint/credit-usage) |
| Hugging Face | HF_TOKEN | [GET /api/whoami-v2](https://huggingface.co/docs/hub/oauth) |
| Groq | GROQ_API_KEY | [SDK models.list](https://console.groq.com/docs/api-reference), no completion |
| Gemini | Gemini_API_KEY | [GET /v1beta/models](https://ai.google.dev/api/models), page size 1; mapped to GEMINI_API_KEY |
| Mistral | Mistral_API_TOKEN | [GET /v1/models](https://docs.mistral.ai/api/endpoint/models), mapped to MISTRAL_API_KEY |
| Kaggle | KAGGLE_API_TOKEN | [CLI kernels list --mine](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md), no GPU/CPU job |

Use dedicated scoped credentials. Do not send keys through chat or commit them.
Cloudflare account IDs are treated as confidential and validated as 32 hex digits.
Account-owned tokens cannot be validated by the user-token endpoint without an account ID.
An active user-token result without an account ID is partial verification only.

## Interpretation

- authenticated: expected successful metadata response (or successful Kaggle CLI).
- missing_secret / invalid_secret_format / invalid_account_id_format: check GitHub configuration.
- token_active_account_id_missing / account_id_missing_token_unverified: add the account ID.
- unauthorized / forbidden_or_edge_block: investigate credentials, permissions or edge restrictions.
- billing_required / rate_limited: stop; do not upgrade or retry automatically.
- redirect_blocked / provider_error / unexpected_http / unverified_response / network_error:
  inconclusive; inspect only sanitized status and official documentation.
- cli_failed / cli_argument_error / sdk_error / dependency_missing / timeout / internal_error / network_or_cli_error:
  inconclusive. Kaggle CLI discards stdout and captures stderr only for fixed status classification; no raw output is logged.
- present_not_tested: presence-only mode; no request made.

Direct REST calls use verified HTTPS, no redirects, no retries, 15-second socket timeout and
1 MiB body cap. Groq uses the existing approved SDK version, no retries or redirect following.
Kaggle invokes the existing approved CLI version once with 45-second subprocess timeout and
a temporary config directory; it uses the previously verified default single-page listing (20 items). Its internal request behavior is up to that CLI.
Neither SDK response bodies nor CLI output are printed. A Cloudflare metadata success does
not prove inference scope. No quota/plan data is retained, no autonomous provider selection.
If pricing or endpoint policy changes, review the allowlist before running again.

For a non-network presence check in an authorized environment:
`python3 -m minaaihub.connection_health all`.
Live mode requires explicit `--live`; cloud workflow supplies it on the approved trigger.
