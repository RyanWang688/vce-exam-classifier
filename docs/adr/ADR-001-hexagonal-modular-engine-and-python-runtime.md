# ADR-001: Hexagonal Modular Engine & Python 3.13 + SQLite WAL Runtime

## Status
Accepted

## Context
`vce-exam-classifier` currently embeds all business logic, IndexedDB access, Gemini calls, and UI rendering inside a single 11,869-line `index.html`, with a thin Wix Velo wrapper (`wix/backend/vceCore.js`). While convenient for local browser demos, it cannot run symbolic CAS verification (SymPy), scale retrieval to 100k–1M questions, isolate multi-teacher tenants, or run in CI without a browser.

## Decision
Build the next-generation Mathematical Intelligence Engine (`engine/`) in **Python 3.13** using a **Hexagonal (Ports & Adapters)** modular monolith packaged via `uv`, backed by **SQLite (WAL mode + FTS5)** for local/single-node persistence and **FastAPI** for HTTP integration, while maintaining lossless `schema_version = 2` `bank.json` / `.zip` interoperability with `index.html` and Wix.

## Alternatives Considered
1. **Continue extending `index.html` in browser JavaScript**: Zero deployment overhead, but lacks mature symbolic CAS (SymPy), cannot scale beyond browser RAM (~5k–10k items), exposes Wix 14-second backend limits, and blocks server-side multi-tenant security.
2. **Microservices (separate services for Math, Retrieval, Memory, Generation)**: High operational complexity and serialization latency for a small engineering team; premature before domain boundaries stabilize.
3. **External PostgreSQL + pgvector + Qdrant from Day 1**: Higher setup friction for local evaluation/CI; deferred behind repository `Protocol` ports so PostgreSQL/pgvector can be plugged in when scaling past 250k–1M concurrent multi-user records.

## Performance & Maintenance Trade-offs
- **Gained**: Native SymPy CAS, SQLite FTS5 BM25 + NumPy/SciPy vector search in sub-second latency, 95%+ pytest coverage in CI, zero vendor/Wix lock-in.
- **Given up**: Requires Python runtime (local server or Cloud Run container) alongside the static `index.html` / Wix frontend.

## Migration & Rollback Strategy
- `engine/src/mie/data/migration.py` implements bidirectional `vce-question-bank` `schema_version = 2` ↔ `schema_version = 3` adapters.
- `index.html` and `wix/backend/` remain completely functional without requiring MIE. If MIE is unavailable or rolled back, teachers continue using `index.html` / Wix directly via exported v2 ZIPs.
