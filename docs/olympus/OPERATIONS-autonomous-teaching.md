# Running the autonomous teaching system (development) — Production: HOLD

## Runtime

- Python 3.13 with `olympus_platform/requirements.lock.txt`, plus `anthropic` (official SDK) for live model calls.
- Typst is used through the `typst` Python package. Fonts are the ones bundled with Typst or installed on the
  machine; nothing is downloaded at run time.
- The API binds to 127.0.0.1 only: `python -m olympus_platform.api.run_api`. OpenAPI document:
  `docs/olympus/openapi-v1.json`, which CI keeps current.
- CI (`.github/workflows/olympus-platform.yml`) runs ruff, the unit tests and the OpenAPI check. It never calls a
  paid model.

## Credentials and live calls

- Keys are read from the environment only and are never logged or printed: `ANTHROPIC_API_KEY`, and
  `OPENAI_API_KEY` / `GEMINI_API_KEY` when those providers are approved.
- A provider is enabled only when its key is present and `OLYMPUS_GATEWAY_LIVE=1`.
- Every call is written to the run's `ledger.sqlite`: task, prompt version, model, tokens, cost and latency.
  `gateway.tasks.spent(gw)` totals it.
- Every generation command takes `--max-usd` and stops cleanly at the cap. Runs are resumable.

## Switching models

Routes live in `gateway/tasks.py::ROUTES`. Override them without code changes:

```
OLYMPUS_ROUTES='{"item_authoring": {"provider": "anthropic", "model": "claude-opus-5-5", "effort": "high", "max_tokens": 16000}}'
```

- A new provider needs an adapter built on its official SDK, a contract test, and a data-class policy in the
  gateway.
- A future fine-tuned model is one more route entry, with provider `local` or a hosted endpoint.
- Keep the independent solver on a different model family or route from the author where possible.

## Commands

| Task | Command |
|---|---|
| Diversity study (frozen protocol) | `python -m olympus_platform.authoring.run_diversity OUT --max-usd N` |
| Exam 1 / Exam 2 | `python -m olympus_platform.authoring.exam OUT --exam 1 --max-usd N` |
| Judge stored attempts again after a verifier fix (paid review) | `python -m olympus_platform.authoring.exam OUT --exam 2 --recheck SLOT:ID,ID --max-usd N` |
| Typeset a complete exam | `python -m olympus_platform.authoring.exam OUT --exam 1 --press` |
| Teaching-loop acceptance (simulated) | `python -m olympus_platform.acceptance.teaching_cycle OUT --exam1 E1DIR --bank DIRS --cycles 4 --max-usd N` |
| Score acceptance | `python -m olympus_platform.acceptance.analyse OUT` |

## Data rules (unchanged by this work)

- Split v4, CC1 and the sealed blind set are not read.
- Protected examinations are never sent to a model.
- Student data is never used for training or by external services without explicit consent.
- Records are append-only. A resubmission supersedes; nothing is deleted.
