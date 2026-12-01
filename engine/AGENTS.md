# engine/AGENTS.md — Mathematical Intelligence Engine Engineering Standards

This document governs all development inside `engine/` and `docs/` for the VCE Mathematical Intelligence Engine (`mie`).

## 1. Architectural & Dependency Rules (Hexagonal)
- **Core modules** (`mie.data`, `mie.ground_truth`, `mie.math_engine`, `mie.retrieval`, `mie.memory`, `mie.generation`, `mie.benchmarks`) MUST remain independent of web frameworks (`fastapi`), Wix Velo (`wix/`), and vendor AI SDKs (`google-genai`, `openai`, `anthropic`).
- External integrations live exclusively in adapters (`mie.api`, `mie.ai_gateway.providers`, `mie.data.migration.VceBankAdapter`).
- Do **not** modify Claude's active exam-parsing monolith (`index.html`, `tools/corpus/*`, `wix/*`) from MIE feature work; integrate via versioned JSON contracts (`docs/contracts/`) and backward-compatible `vce-question-bank` `schema_version = 2` export/import.

## 2. Mathematical Verification Epistemic Discipline
- Every mathematical verification check MUST return one of the 4 states: `proved_correct`, `proved_incorrect`, `numerically_plausible_unproved`, or `unverifiable`.
- **Never** promote finite numeric sampling to `proved_correct`.
- **Never** judge expression equivalence without checking real/specified domain alignment (e.g., $\ln(x^2)$ vs $2\ln(x)$, $\frac{x^2-1}{x-1}$ vs $x+1$, $\sqrt{x^2}$ vs $x$).
- Unverified AI outputs MUST stay in `pending_teacher_review` and MUST NOT enter `production` without human `reviewer_id`.

## 3. Data Isolation, Local-First & Quota Governance
- `holdout_sealed` and `blind_external_sealed` splits are blocked at `SQLiteQuestionRepository` for all non-evaluation callers; `SealedEvaluationEngine` emits aggregate metrics only.
- **Never** commit raw exam PDFs/DOCX, screenshots, official answers, copyrighted stems, SQLite DBs, or API keys.
- **Local-First Principle**: Conventional tests, parsing, symbolic/numeric math checks, JSON schema & mark-sum validation, SQL queries, dedupe, and parametric question synthesis MUST NEVER call external LLMs (`P3_LOCAL_ONLY` tasks are hard-blocked by `QuotaAwareScheduler`).
- **Quota & Authorization Gate**: Paid APIs require `MIE_ALLOW_PAID_API=1`; free Gemini tier requires explicit `MIE_ALLOW_GEMINI_FREE_API=1`. Never hardcode provider free-tier caps — configure via `QuotaPolicy`, reserve `P0_CRITICAL` headroom, check `PersistentRequestCache` (`FRESH_ORIGINAL_BYPASS` for novel generation) before reserving quota, repair deterministic schema/math errors locally (`attempt_local_repair`), and pause cleanly on 429 `QuotaPausedError`.
- Audit logs must support external HMAC-signed Merkle verification (`export_audit_checkpoint` / `verify_audit_against_checkpoint`).

## 4. Anti-Patch & Quality Gate Discipline
Before committing any change inside `engine/`:
1. `uv run ruff check src tests benchmarks` — 0 errors.
2. `uv run pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing` — 100% pass, `>= 95%` core coverage.
3. Update relevant ADRs (`docs/adr/`) and contracts (`docs/contracts/`) if schemas or architecture change.

## 5. Permanent Engineering Mandate — World-Class Quality Standard
All ongoing work inside `engine/` and `docs/` adheres to world-class software engineering, mathematical rigor, educational validity, and production reliability standards:
1. Solve root causes through clean architecture and mathematical correctness; never paper over bugs with test-specific hardcoding or lowered acceptance bars.
2. Treat external AI APIs as scarce cognitive resources (Local-First: deterministic math engines, `mie.vcaa` knowledge, `mie.memory`, `mie.retrieval`, and `ParametricMathSynthesizer` handle all deterministic work).
3. Maintain strict 5-tier verification honesty: distinguish **Implemented**, **Offline Deterministic Verified**, **Simulated/Mock Verified**, **Independent Real-Corpus Verified**, and **Live Production Verified / Unverified** — never present simulated or finite-test results as real production acceptance.
4. Keep conceptual boundaries explicit: **Persistent Structured Memory** (versioned rules/feedback/preferences), **Hybrid Retrieval (RAG)**, **Parametric Symbolic Synthesis**, and **Model Weight Training** (not performed here).
5. Respect data provenance, quarantine low-confidence/damaged parsed inputs before RAG indexing, preserve audit trails and reproducible benchmark history, and never execute unauthorized paid or free external API calls or modify another engineer's active `main` files.
