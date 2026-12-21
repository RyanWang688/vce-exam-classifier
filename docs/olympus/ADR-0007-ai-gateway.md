# ADR-0007 — AI Gateway (P7)

Status: accepted for development · Production: HOLD · **No live model calls are made by this build**

## Decision

Every model call goes through `olympus_platform/gateway.Gateway`. The gateway enforces policy
before any adapter runs; callers cannot bypass it.

| rule | enforcement |
|---|---|
| personal data | data class `pii` is refused for every provider (pseudonymise first) |
| authorised exam content | `protected_exam` is refused for every external provider; local adapters only (CC1 / §03 rule 6) |
| independent solving | purpose `independent_solve` with `answer_key` data is refused (directive: no author answers or hidden parameters) |
| learner data | `learner` data needs the envelope from `Store.external_payload` (consent checked, keyed pseudonym, name refused) |
| live switch | external calls need `OLYMPUS_GATEWAY_LIVE=1` **and** an enabled provider. Both are off by default. |
| budgets | per-school monthly token and USD caps, checked with an upper-bound estimate before the call |
| ledger | append-only SQLite record of each call: provider, model actually used, tokens, cache reads, cost, latency, status (ok / refusal / refused / error), request SHA-256. Prompt and response text are never stored. |

## Providers

- **Anthropic.** Uses the official `anthropic` Python SDK, imported only for a live call. It is not
  in the platform lock, so installing it is a deliberate deployment step. The adapter:
  - defaults to `claude-opus-5-5`, priced at $4 / $20 per million tokens;
  - sets `output_config.effort` (default `medium`);
  - leaves thinking adaptive (no `thinking` field);
  - opts into server-side refusal fallbacks (`fallbacks: "default"`);
  - treats `stop_reason == "refusal"` as no text and logs it.
- **Local rules.** Deterministic templates with no model and no cost. It is the offline default
  and the only provider allowed to see `protected_exam` content.
- **OpenAI and Gemini.** Registered but **disabled**: no adapter is written until one can be
  built and reviewed against those providers' official SDK documentation. Guessed API code is
  not shipped.
- **Fine-tuned models.** These are added as `Provider(kind="fine_tuned")` with their own adapter.
  Training data may be exported only through `Store.external_payload(..., "training")`, which
  requires recorded consent. Fine-tuning is not a prerequisite for anything in the product
  (directive).

Tests: `olympus_platform/tests/test_gateway.py` (7). They use an injected fake SDK client and make
no network calls.
