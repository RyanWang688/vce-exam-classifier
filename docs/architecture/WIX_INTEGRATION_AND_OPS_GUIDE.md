# Wix Integration & Operations Guide

## 1. Architecture & Compatibility Strategy

The core VCE Mathematical Intelligence Engine (`engine/src/mie/`) has **zero runtime dependencies on Wix Velo**. All existing files in `D:\workshop\vce-exam-classifier` (`index.html`, `wix/*`, `tools/corpus/*`) remain unmodified on `main`. Integration occurs strictly through versioned REST contracts (`docs/contracts/`) and the backward-compatible `vce-question-bank` `schema_version = 2` bridge (`mie.data.migration.VceBankAdapter`).

---

## 2. Local Development & Service Startup

### Prerequisites
- Python `>= 3.12` (tested on `3.13.18`) and `uv`

### Install & Run Tests
```powershell
cd engine
uv sync
uv run ruff check src tests benchmarks
uv run pytest --cov=mie --cov-fail-under=95 --cov-report=term-missing
```

### Start FastAPI Service Locally
```powershell
cd engine
$env:MIE_DATA_DIR = ".\tmp-bench"
uv run uvicorn mie.api.app:create_app --factory --host 127.0.0.1 --port 8080
```
- `MIE_ALLOW_PAID_API` defaults to unset (`!= "1"`), keeping external paid adapters (`GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`) hard-blocked while using `DeterministicMockProvider` or local `OllamaLocalAdapter`.
- Replace `token_map` (`create_app(token_map=...)`) with production JWT/Wix authentication middleware before deploying beyond localhost.

---

## 3. REST Endpoints & Legacy Bank v2 Bridge

Full OpenAPI spec is exported at `docs/contracts/openapi.json` alongside JSON Schemas (`question.schema.json`, `paper.schema.json`, `memory_rule.schema.json`, `ai_gateway.schema.json`).

| Method & Path | Role Required | Purpose |
|---|---|---|
| `GET /v1/health` | Public | Liveness check + count of non-sealed questions |
| `POST /v1/verify/equivalence` | Teacher / Admin | SymPy + 50-digit `mpmath` domain-aware verification (`VerifyEquivalencePayload`) |
| `POST /v1/questions/search` | Teacher / Admin | Hybrid BM25 + MathAST + SVD RRF/MMR search scoped by `tenant_id` |
| `GET /v1/questions/{source_id}` | Teacher / Admin | Fetch question (`404` for cross-tenant; `DatasetLeakageError` on sealed splits) |
| `POST /v1/generate` | Teacher / Admin | Run `AutonomousGenerationPipeline`, staging result in `PENDING_TEACHER_REVIEW` |
| `POST /v1/questions/{source_id}/review` | Teacher / Admin | Teacher `approve`/`reject` transition (`TEACHER_APPROVED` / `REJECTED`) + feedback log |
| `POST /v1/memory/rules/propose` | Teacher / Admin | Propose `DRAFT_PROPOSED` memory rule |
| `POST /v1/memory/rules/{rule_id}/approve` | Teacher / Admin | Human approval gate into `ACTIVE_APPROVED` (with conflict check) |
| `POST /v1/compat/bank-import` | Teacher / Admin | Import legacy `vce-question-bank` `schema_version = 1` or `2` JSON into Canonical v3 SQLite |
| `GET /v1/compat/bank-export` | Teacher / Admin | Export tenant + shared bank back to `vce-question-bank` `schema_version = 2` JSON + `specs` |

---

## 4. Wix Velo Integration (Overcoming the 14-Second Backend Timeout)

Existing `wix/backend/vceCore.js` faces Wix Velo's 14-second web-method execution timeout and 450 KB payload cap (`MAX_JSON`), previously mitigated via `VceAiJobs` polling.

To integrate MIE cleanly without blocking Wix web requests:
1. **Deploy MIE FastAPI on Cloud Run** (minimum 1 vCPU, 1–2 GB RAM, persistent volume or managed PostgreSQL adapter for production multi-instance deployments).
2. **Synchronous Calls (`< 1s` P95)**: Route `POST /v1/verify/equivalence` (`82.3 ms` P95) and `POST /v1/questions/search` (`56.92 ms` P95 at 10k; `< 350 ms` P95 at 100k) directly from Wix Velo backend with short timeouts and circuit breaking.
3. **Async Generation (`POST /v1/generate`)**: Trigger generation asynchronously from `VceAiJobs` (or Cloud Tasks / background worker) so multi-attempt SymPy verification and LLM synthesis never hit Wix's 14-second cutoff; poll status until the staged `PENDING_TEACHER_REVIEW` item is ready for `index.html` teacher review.
4. **Zero-Rewrite Migration**: Export existing `index.html` `bank.json` (excluding `holdout` items or keeping `holdout_sealed` strictly offline) into `/v1/compat/bank-import`; continue exporting reviewed items back via `/v1/compat/bank-export`.

---

## 5. Operations: Backup, Restore & Reversible Migrations

- **SQLite WAL Mode**: `SQLiteQuestionRepository` enables `PRAGMA journal_mode=WAL;` and `PRAGMA synchronous=NORMAL;`. For online backups, use SQLite's `.backup` API or quiesce writes before copying `.db` + `-wal` + `-shm` together.
- **Reversible Schema Migrations**: `MigrationRunner` tracks checksums in `schema_migrations` across `CORE_MIGRATIONS` (`v1`: core tables & FTS5, `v2`: `idx_q_ordered_filter` & `idx_q_tenant_ordered`).
  - `runner.apply_all(backup_dir=...)` copies a pre-migration `.bak` file and automatically restores it on failure, raising `MigrationError`.
  - `runner.rollback_to(target_version)` executes `down_sql` in reverse version order.

---

## 6. Known Operational Limitations

1. **Single-Process SQLite + In-Memory Vectors**: Appropriate up to ~100k questions (`~94 s` index build at 100k, in-memory SVD matrix + inverted AST index). Multi-replica horizontal scaling at 1M+ questions requires swapping the repository and `EmbeddingProviderPort` adapters to PostgreSQL + `pgvector` HNSW (see `docs/reports/PERFORMANCE_REPORT.md`).
2. **Auth Middleware**: Built-in `token_map` in `create_app()` is a reference stub for tests/local dev and must be wired to real JWT/Wix session verification in production.
3. **Live Vendor Adapters**: `_GuardedHttpAdapter` blocks real HTTP calls unless `MIE_ALLOW_PAID_API=1` and raises `NotImplementedError` until live vendor transport implementations are activated.
