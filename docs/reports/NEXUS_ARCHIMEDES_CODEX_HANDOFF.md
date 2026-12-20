# PROJECT ARCHIMEDES — Formal Mathematical Intelligence Kernel Handoff

**Branch**: `feature/convergence-final-integration`
**Protocol Version**: `nexus-math-service/v2`
**Kernel Version**: `sympy-1.14.0+z3-5.5.0`
**Production Status**: **HOLD**

---

## 1. Universal Mathematical Invariants Enforced (Zero Per-Case Patching)

All 7 independent review defects reproduced on `0be54d5` are now rejected structurally by four general invariants inside [kernel.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/archimedes/kernel.py):

1. **Object Validity Precondition (`validate_math_object`)**:
   - Discrete Binomial: enforces `n ∈ ℤ⁺`, `0 ≤ k ≤ n`, `0 ≤ p ≤ 1`.
   - Continuous PDF: enforces bounded support, non-negativity, **and `∫ f(x) dx = 1`** *before* any moment/tail/median calculation.
   - Sample SE: Z3 proves integer sample count `n · p̂ ∈ ℤ`.
   - Periodic functions: enforces nonzero finite frequency and **`period = 2π / |freq| > 0`**.
2. **Universal Answer-Comparison Post-Check**: every branch compares its independently computed result against `claimed_answer` (catching e.g. `pdf_normalize` / `ode_check` with `claimed=999`).
3. **Complete Solution Sets (`sp.solveset`)**: uses `sp.solveset(..., domain=dom_set)` everywhere; infinite periodic or conditional sets are **never** accepted as matching a finite tuple.
4. **Structural MCQ & Canonical SHA-256 Hashing**: whenever `options` is non-empty, key in `A..E`, 5 pairwise-distinct options, and unique match at `key` are mandatory. `canonical_content_hash()` binds **every** field (context, prompt, math object, domain, conditions, options, key, graph hash, rubric, marks, backend & protocol versions).

---

## 2. Durable, Immutable, Token-Authenticated Registry

[registry.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/archimedes/registry.py) (`PersistentVerifiedRegistry`):
- Backed by SQLite (`BEGIN IMMEDIATE` concurrency safety).
- Rejects forged `status="verified"` without a valid kernel-minted `proof_token`.
- Idempotent on identical `(question_id, content_version, part_id, obligation_id)`.
- Raises `ValueError("Immutable version violation")` on any attempted overwrite.
- `grade_submission()` reads reference answers and marks **strictly** from SQLite (never trusts caller-supplied answers or marks).

---

## 3. Open-Source Backend Status Matrix

| Backend | Version | License | Live Status |
|---|---|---|---|
| `SymPy` | `1.14.0` | BSD | **LIVE** (`solveset`, calculus, sets, exact arithmetic) |
| `Z3 SMT` (`z3-solver`) | `5.5.0.0` | MIT | **LIVE** (`SAT`/`UNSAT`/`UNKNOWN`, inequalities, integer counts, coincidence) |
| `Math-Verify` | `0.9.0` | Apache-2.0 | **LIVE** (single-process safe mode on Windows) |
| `Hypothesis` | `6.170.27` | MPL-2.0 | **LIVE** (property-based testing) |
| `Maxima` | `5.49.0` | GPLv2 (external CLI) | **AWAITING UAC APPROVAL** (`0x800704c7` in headless run) |
| `STACK` / `Numbas` | — | GPL-3.0 / Apache-2.0 | Numbas `.exam` exporter + Node.js validation LIVE; live STACK/goemaxima requires Maxima install |

One-time Maxima install command for elevated PowerShell:
```powershell
winget install --id MaximaTeam.Maxima --location "D:\workshop\vce-tools\maxima" --accept-package-agreements --accept-source-agreements
```

---

## 4. Next Step for Codex / ATHENA (Sole Integration Lead)
- Emit canonical `ObligationBundle` payloads per part (with `graph_hash`, `options`, `key`, `domain`, and `rubric`) directly to `mie.archimedes.solve_and_verify()` and `PersistentVerifiedRegistry.register_proof()`.
- Use `mie.archimedes.verify_graph_spec()` to independently verify plotted curve traces and intercepts.
- Keep **`Production Status: HOLD`** until Maxima live cross-verification, ATHENA's complete 120-mark MM1+MM2 live run, and independent human teacher review are complete.
