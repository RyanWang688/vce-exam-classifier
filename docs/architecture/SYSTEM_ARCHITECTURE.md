# System Architecture: VCE Mathematical Intelligence Engine (MIE)

## 1. Architectural Style & Dependency Rule

MIE follows **Hexagonal Architecture (Ports & Adapters)** inside a modular Python package (`engine/src/mie/`).

- **Core Domain & Engines** (`data`, `ground_truth`, `math_engine`, `retrieval`, `memory`, `generation`, `benchmarks`) depend **only** on pure Python, Pydantic contracts, SymPy, and NumPy/SciPy.
- **Core modules MUST NOT import** `fastapi`, `httpx`, `wix`, or any specific vendor AI SDK (`google-genai`, `openai`, `anthropic`).
- All external I/O (databases, AI providers, embedding models, HTTP transport, legacy `bank.json` v2 serialization) enters through explicit Ports (`Protocol` interfaces) and Adapters.

```mermaid
flowchart TB
    subgraph Clients["External Clients & Legacy Systems"]
        HTML["index.html (Local / Wix iframe)"]
        WIX["Wix Velo Backend (vce.web.js / vceCore.js)"]
        CLI["Offline Evaluation / Benchmark CLI"]
    end

    subgraph Adapters["Inbound & Outbound Adapters"]
        API["FastAPI REST Gateway (api/app.py)<br/>Auth, RBAC, TenantContext, RateLimit"]
        COMPAT["Legacy Bank v2 Adapter (data/migration.py)<br/>bank.json / ZIP v2 <-> v3"]
        MOCK["DeterministicMockProvider"]
        GEMINI["Gemini / OpenAI / Anthropic / Ollama Adapters<br/>(Guarded by MIE_ALLOW_PAID_API)"]
        SQLITE["SQLite WAL + FTS5 + SVD Index"]
    end

    subgraph Core["Hexagonal Core (Vendor & Framework Independent)"]
        GEN["G: 17-Stage Autonomous Generation"]
        MEM["E: Persistent Memory & Rule DAG"]
        RET["D: Hybrid Math Retrieval (BM25 + AST + SVD)"]
        MATH["C: Symbolic & Numeric Math Verification"]
        GW["F: Multi-Provider AI Gateway & Router"]
        GT["B: Ground Truth & Sealed Eval Engine"]
        DATA["A: Canonical Data Contracts & Split Guard"]
    end

    HTML --> API
    WIX --> API
    CLI --> GEN & GT
    API --> GEN & RET & MEM & MATH & COMPAT
    GEN --> MEM & RET & MATH & GW & DATA
    RET --> DATA & MATH
    MEM --> DATA
    GW --> MOCK & GEMINI
    DATA --> SQLITE
    COMPAT --> DATA
```

## 2. Module Boundaries & Responsibilities

| Module | Package | Primary Responsibility | Strict Invariant |
|---|---|---|---|
| **A. Data Foundation** | `mie.data` | Canonical v3 Pydantic schemas, VCAA taxonomy, v1/v2↔v3 migration, SQLite WAL storage, multi-layer dedupe, split isolation | `holdout_sealed` and `blind_external_sealed` rows are blocked at the repository query layer for all non-evaluation callers |
| **B. Ground Truth & Eval** | `mie.ground_truth` | Structured ground truth parsing/validation, isolated sealed blind-test evaluation | Sealed evaluations emit aggregate metrics only; zero item-level leakage to memory or generation |
| **C. Math Verification** | `mie.math_engine` | Safe LaTeX/OMML AST parsing, domain-aware equivalence, equations, calculus, probability, matrices, recurrences, figure consistency | Epistemic 4-state verdict; finite sampling can never emit `PROVED_CORRECT` |
| **D. Hybrid Retrieval** | `mie.retrieval` | FTS5 BM25 + MathAST structural n-grams + SVD dense vectors + RRF + MMR diversity | Facet & tenant pre-filtering before ranking; sealed splits excluded |
| **E. Persistent Memory** | `mie.memory` | Versioned rule DAG, conflict detection, human approval gate, failure-case store, token-budgeted context compiler | AI feedback creates `DRAFT_PROPOSED` only; activation requires human `reviewer_id` |
| **F. AI Gateway** | `mie.ai_gateway` | Provider abstraction, router, idempotency cache, token-bucket rate limiter, circuit breaker, failover, budget ledger, redacted audit | Paid APIs blocked unless `MIE_ALLOW_PAID_API=1`; zero secrets in logs |
| **G. Question Generation** | `mie.generation` | 17-stage pipeline combining SymPy parametric synthesis, hybrid retrieval, dual verification, duplicate gate, and teacher staging | Generated items enter `PENDING_TEACHER_REVIEW`; only explicit teacher approval promotes to `PRODUCTION` |
| **H. QA & API** | `mie.benchmarks`, `mie.api` | Reproducible multi-model benchmark suite (`vce_bench_v1`), FastAPI service, Wix bridge | Every response carries `provenance`, `rule_versions`, and `request_id` |

## 3. Security & Multi-Tenancy Model

1. **Tenant Isolation**: Every repository read/write scopes by `tenant_id` (`shared_vcaa` read-only global corpus + private teacher/school `tenant_id`).
2. **Trust Boundary for Untrusted Inputs**: Extracted PDF/OCR strings and user prompts are sanitized against prompt-injection patterns and delimited in structured data fields before entering LLM templates; LaTeX inputs are length- and depth-bounded prior to parsing.
3. **Audit Trail**: Security-sensitive actions (rule approval/rollback, question promotion, sealed evaluation runs, budget changes) append to a hash-chained `audit_log` table.
