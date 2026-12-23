# Cloud-only roadmap (2026-12-23)
No local model downloads or services on the user's PC. Use GitHub Actions exclusively for bounded project checks, not unrelated compute or continuous hosting. All public repository material is public. Keep user data out of public logs and external free-tier APIs unless explicitly authorized. No paid activation or automatic quota bypass.
 
## Provider shortlist
- Existing Groq: live three-model debate validated.
- Gemini: user-created secret Gemini_API_KEY; read-only models check first. Confirm project free tier, actual quotas, and data use before generation. https://aistudio.google.com/billing and https://ai.google.dev/gemini-api/docs/pricing
- Mistral: user-created secret Mistral_API_TOKEN; official free mode does not include API generation. Keep disabled unless user chooses authorized entitlement. https://docs.mistral.ai/admin/billing-usage/usage-limits/
- OpenRouter: free model variants only, 50 daily requests without credit purchase as published; avoid paid fallback. https://openrouter.ai/docs/faq
- Cloudflare Workers AI: free daily allocation 10,000 neurons, eligible models only; Workers Free, no paid activation. Also consider D1 for private project metadata. https://developers.cloudflare.com/workers-ai/platform/pricing/
- Supabase: alternative private memory store, free plan database 500MB per project, pauses after inactivity. Use least privilege. https://supabase.com/pricing
- Firecrawl: optional cloud web extraction, 1,000 free credits/month currently published, review reuse rights and actual quota. https://www.firecrawl.dev/pricing
- Hugging Face: datasets/models and limited inference; not a main inference budget. https://huggingface.co/docs/inference-providers/en/pricing
- World Bank indicators: open data, no API key. https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation

## Build order (not implemented by this document)
The [single-manager architecture](single-manager.md) is agreed: ChatGPT primary, Gemini standby, selected workers; offline transactional state and handoff implemented first. Live orchestration remains blocked until cost and private deployment gates are satisfied.
1. Provider registry and authenticated read-only checks implemented in [Connection Health Check](connection-health.md); free-plan attestation and billing eligibility enforcement remain pending.
2. Usage accounting from actual API metadata, per-request budgets, no-charge eligibility enforcement, stop on exhaustion.
3. Lightweight deterministic prompt pruning/deduplication; language optimization with fidelity tests and actual token usage comparison. LLMLingua requires a model runtime; defer unless a suitable separately authorized cloud resource exists.
4. Provider adapter evaluation: LiteLLM (https://github.com/BerriAI/litellm) and LangGraph (https://github.com/langchain-ai/langgraph) for orchestration; keep current lightweight code until complexity justifies dependencies. Pin and review licenses before installation.
5. Task routing, bounded parallel/debate workflows, early stopping, evidence evaluation.
6. Private persistent memory and exact cache with versioned inputs; semantic cache only after quality tests (not for stale or time-sensitive facts).
7. Authorized Kaggle research submission/retrieval and public data connectors; clinical/private/financial datasets stay outside the public repo.
8. Cloud-only private task ingress/API with authentication, short-lived scoped credentials, no arbitrary shell or generated-code execution. Do not publish user tasks to GitHub.
