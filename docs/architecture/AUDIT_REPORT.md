# Technical Audit Report: `vce-exam-classifier` Baseline

- **Audit Date**: 2026-12-01
- **Target Baseline**: `origin/main` (`458df07`)
- **Scope**: `index.html` (11,869 lines), `docs/DATA_SCHEMA.md`, `wix/backend/vceCore.js`, `tests/bank-check.js`, `tests/mock-ai.js`, `tools/corpus/*`
- **Auditors**: Chief Software Architect, Chief AI Engineer, Application Security Engineer

## 1. Executive Summary

The existing `vce-exam-classifier` repository is an impressive single-file browser prototype (`index.html`) paired with a thin Wix Velo adapter (`wix/backend/vceCore.js`) and an offline Python evaluation harness (`tools/corpus/`). Claude's exam parsing, formula glyph recovery, crop reconciliation, and rule-based topic classification pipeline have achieved strong empirical rigor on the 615-paper corpus.

However, from an enterprise **Mathematical Intelligence Engine** perspective (question verification, hybrid retrieval, persistent learning, multi-provider AI gateway, and autonomous generation), the current codebase exhibits **six structural architectural bottlenecks** that cannot be fixed by incremental patches or prompt engineering.

## 2. Detailed Audit Findings

| Area | Current Implementation | Enterprise / Architectural Defect | Risk Severity |
|---|---|---|---|
| **1. Code Topology & Coupling** | 11,869-line single HTML file (`index.html`) mixing DOM rendering, IndexedDB storage, Gemini HTTP calls, KaTeX/math.js rendering, question generation, and exam assembly. | Zero module boundaries or static type contracts; domain logic cannot be unit-tested outside a browser DOM or deployed as a server-side intelligence service. | **Critical** |
| **2. Data Schema & Consistency** | `schema_version = 2` (`docs/DATA_SCHEMA.md`). Parsed questions store `sub_parts`; AI-generated questions store `gen_parts` (`index.html:L7425`); `created` vs `created_at` drift (`L7435` vs `DATA_SCHEMA.md`). Parsed items lack structured `answers` / `marking` fields and `split_set` leakage tags. | Dual-representation drift forces every downstream consumer (search, assembly, export) to handle inconsistent fields (`row.sub_parts \|\| row.gen_parts`). No runtime JSON Schema validation on ingest. | **High** |
| **3. Storage & Scaling** | Client-side IndexedDB (`getAll()` scans); Wix `bankGetAll` fetches 300-item pages into browser RAM (`index.html:L10060`). `tests/bank-check.js` benchmarks 5,000 rows in memory. | Full-table scans fail to scale to 100k–1M questions. In Wix mode, fetching 100k JSON blobs (`~3–5 KB` each = `300–500 MB`) over Velo web methods crashes browser memory and exceeds timeouts. | **Critical** |
| **4. Mathematical Verification** | `KaTeX` syntax check (`latexProblems`, `L7296`), `math.js` 51-point plot check (`checkFigure`, `L7615`), and LLM self-compare (`COMPARE_SCHEMA`, `L7236`, `L7392`). `sameAnswer` (`L7371`) only strips whitespace/`\left`/`\right`. | **High false-positive & false-negative risk**: Cannot prove symbolic equivalence (e.g., `(x+1)^2` vs `x^2+2x+1`), misses domain traps (`ln(x^2)` vs `2ln(x)`), relies on LLM to judge mathematical equivalence, and cannot verify calculus, matrices, distributions, or equation solution sets. | **Critical** |
| **5. Retrieval & Search** | `searchScore()` (`index.html:L6874`) converts LaTeX to plain text (`latexToPlain`) and scores token stems + 15 hardcoded synonyms via linear $O(N)$ JavaScript scan. | Destroys mathematical structure (`\int x e^{2x} dx` vs `\int x e^{-x} dx` look nearly identical as plain words; `2^x` vs `x^2` collapse). Cannot rank by formula AST similarity, pedagogical metadata, or semantic intent. | **High** |
| **6. Persistent Memory & Governance** | `DEFAULT_SPEC` flat Markdown string (`L7096`). `suggestFromFeedback()` (`L7197`) sends accumulated rejections to Gemini and asks it to rewrite the entire spec. | Unbounded prompt growth risk; no rule priority, scope filtering, or conflict detection; wholesale LLM rewrites can silently drop critical VCAA constraints; no structured failure-pattern memory. | **High** |
| **7. AI Gateway & Reliability** | Hardcoded `generativelanguage.googleapis.com` URL (`L679`, `vceCore.js:L26`). Only 1 retry (`postWithRetry`), 2-attempt loop (`L7406`), no circuit breaker, no multi-provider routing, no cost budget ledger. | Vendor lock-in to Gemini; fragile under rate limits/outages; `vceCore.js` `aiRun` hits Wix's 14-second backend execution limit (`WIX_GUIDE.md:L24, L94`). | **High** |
| **8. Security & Multi-Tenancy** | `wixHost.targetOrigin()` (`index.html:L10070`) falls back to `'*'`. No per-teacher tenant isolation (`VceQuestions` is global). No prompt-injection boundary between untrusted OCR/PDF text and system instructions. No tamper-evident audit log. | Cross-origin message leakage fallback; untrusted document text injected directly into prompts; no tenant data boundary or cost quota enforcement per teacher. | **High** |

## 3. Strategic Conclusion

Claude's parsing/OCR/cropping work on `index.html` and `tools/corpus/` should continue untouched on `main`. The next-generation **Mathematical Intelligence Engine (`engine/`)** will be engineered as a clean, hexagonal Python 3.13 + SymPy + SQLite WAL/FTS5 + FastAPI platform on `feature/mathematical-intelligence-engine`, communicating with `index.html` and Wix via explicit versioned JSON contracts and backward-compatible `vce-question-bank` `schema_version = 2` export/import adapters.
