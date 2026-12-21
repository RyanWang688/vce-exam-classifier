# Security, Privacy, Governance & Reliability Report

## 1. Threat Model (STRIDE) & Implemented Controls

All controls below are implemented in `engine/src/mie/` and verified by automated tests (`tests/test_security_and_api.py`, `tests/test_data_contracts_and_migration.py`, `tests/test_ground_truth_and_sealing.py`, `tests/test_retrieval_and_memory.py`, `tests/test_gateway_and_generation.py`).

| STRIDE Category | Threat Scenario | Implemented Control | Verification Status |
|---|---|---|---|
| **Spoofing** | Unauthenticated or student callers invoking question generation / review / verification APIs | `require_teacher` dependency in `mie.api.app`: rejects missing/malformed `Bearer` header with `HTTP 401`, invalid tokens with `401`, and non-`Admin`/`Teacher` roles (`Student`) with `HTTP 403`. | Verified (`test_api_rbac_and_multi_tenant_isolation`) |
| **Tampering (Data & Rules)** | AI self-approving generated questions into production or modifying active `MemoryRule` constraints; audit log alteration | `CanonicalQuestion` Pydantic validator blocks `TEACHER_APPROVED` without non-empty human `reviewed_by` when `origin_type == AI_GENERATED`. `PersistentMemoryEngine.approve_rule` raises `GovernanceViolationError` for AI reviewers. `audit_log` uses SHA-256 hash chaining (`prev_hash` $\rightarrow$ `entry_hash`) checked by `verify_audit_chain()`. | Verified (`test_canonical_question_invariants`, `test_audit_chain_tamper`, `test_memory_governance`) |
| **Repudiation** | Untraceable AI outputs or rule changes | Every `CanonicalQuestion` stores `Provenance(origin_type, created_by, reviewed_by, generator_run_id, model_id, prompt_version, spec_rule_versions, request_id)`; rule approvals, rollbacks, and promotions append immutable entries to `audit_log`. | Verified (`test_qa_benchmarks`, `test_api_rbac_and_multi_tenant_isolation`) |
| **Information Disclosure (Multi-Tenant & Sealed Splits)** | Cross-school question access (`school_a` vs `school_b`), sealed `holdout_sealed` / `blind_external_sealed` leakage, or API key exposure in logs | `SQLiteQuestionRepository` scopes every read/query/FTS/retrieval hit to `tenant_id IN (?, 'shared_vcaa')`; cross-tenant `GET /v1/questions/{id}` returns `404`. Sealed splits raise `DatasetLeakageError` outside `allow_sealed=True`, and `SealedEvaluationEngine` emits aggregate counts/rates only. `redact_secrets()` masks `AIza...`, `sk-...`, and `Bearer ...` tokens. | Verified (`test_api_rbac_and_multi_tenant_isolation`, `test_secret_redaction_and_repo_hygiene`, `test_ground_truth_and_sealing`) |
| **Information Disclosure (Copyright & Artifacts)** | Committing raw exam PDFs, DOCX, screenshots, SQLite DBs, or API keys | `.gitignore` excludes `*.pdf`, `*.docx`, `*.doc`, `*.sqlite*`, `*.db*`, `tmp-bench/`, `.env*`; `test_secret_redaction_and_repo_hygiene` scans `engine/` for forbidden binary/DB extensions. | Verified (`test_secret_redaction_and_repo_hygiene`) |
| **Denial of Service & Cost Exhaustion** | LaTeX parser ReDoS/recursion bombs, unbounded external API spend, upstream 429 storms | Bounded LaTeX sanitizer rejects `\def`/`\newcommand`/unbalanced/over-length inputs (API returns `400`). `AIGateway` enforces `TokenBucketLimiter`, `CircuitState` (threshold 3 failures, 30s cooldown) + failover, idempotency cache, and per-tenant `BudgetLedger`. | Verified (`test_api_rbac_and_multi_tenant_isolation`, `test_gateway_and_generation`) |
| **Elevation of Privilege / Prompt Injection** | Untrusted PDF/OCR strings hijacking system prompts via `"ignore previous instructions"`, `"system: you are now"`, `<system>`, or `"reveal api key"` | `sanitize_untrusted_text()` in `mie.ai_gateway.providers` strips injection patterns into `[REDACTED_INSTRUCTION_ATTEMPT]` and flags suspicious payloads before provider dispatch. | Verified (unit tests & `providers.py`) |
| **Unauthorized External Paid API Spend** | Accidental calls to paid Gemini/OpenAI/Anthropic endpoints | `_ensure_paid_api_allowed()` raises `PaidApiAuthorizationError` unless `MIE_ALLOW_PAID_API=1` is explicitly exported. | Verified (`test_gateway_and_generation`) |

---

## 2. Cryptographic & Isolation Details

- **Tamper-Evident Audit Chain**: `SQLiteQuestionRepository.append_audit_log` computes `entry_hash = SHA-256(seq_payload + prev_hash)` anchored from genesis hash `"0" * 64`. Any post-hoc `UPDATE` on historical `audit_log` rows causes `verify_audit_chain()` to return `(False, offending_seq)`.
- **Dataset Split Sealing**: Non-evaluation paths enforce `split_set NOT IN ('holdout_sealed', 'blind_external_sealed')` in both SQL filtering and in-memory index building (`iter_indexable_questions` / `fts_search`).

---

## 3. Known Production Hardening Requirements (`Unverified` in Production Deployment)

1. **Token Verification**: `create_app()` defaults to an in-memory `token_map` (`dev-teacher-a`, `dev-teacher-b`, `dev-admin`, `dev-student`) for local testing. Before Cloud Run / internet exposure, pass a production `token_map` or replace `require_teacher` with signed JWT/OIDC verification integrated with Wix member roles (`Admin`, `Teacher`).
2. **External Transport**: `_GuardedHttpAdapter` (`GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`) intentionally guards live vendor calls behind `MIE_ALLOW_PAID_API=1` and raises `NotImplementedError` until live vendor HTTP client bindings are enabled for a specific deployment environment.
