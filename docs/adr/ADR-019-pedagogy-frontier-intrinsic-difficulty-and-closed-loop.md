# ADR-019: Pedagogy Frontier — Position-Free Intrinsic Difficulty, 10-Dimension Teacher Evaluation & ATHENA Closed Loop

- **Status**: Accepted (Research & Local Verification Stage; `Production Status: HOLD`)
- **Date**: 2026-12-17
- **Predecessor**: [ADR-018-sophia-psychometric-difficulty-and-educational-intelligence.md](file:///D:/workshop/vce-math-intelligence/docs/adr/ADR-018-sophia-psychometric-difficulty-and-educational-intelligence.md) (`Phase IX SOPHIA`)

## 1. Context & Architectural Problem

Phase IX (`SOPHIA`) broke the Phase VIII zero-shot difficulty Tier-3 collapse (`r = -0.1691` -> `Spearman rho = +0.4694` on 33 unseen 2025 MM items), yet relied heavily on exam position (`pos_fraction`, without which correlation dropped to `rho = +0.2941`) and evaluated only a single-subject (`MM`) 33-item holdout without multi-model competition against alternative open-weight reasoning/embedding backbones. Furthermore, mathematical validity alone remained conflated with publishable teaching quality during automated drafting (`mathematically_valid != pedagogically_acceptable`), and closed-loop ATHENA <-> NEXUS draft-audit-revision-reaudit remained unverified end-to-end.

## 2. Decisions

1. **Multi-Model Open-Source Runtime Expansion ([runtime.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/prometheus/runtime.py))**:
   - Added `/v1/embeddings` loopback client support (`LocalFoundationClient.embed`) and `--embedding --pooling last --embd-normalize 2 -np 1` configuration in `LocalLlamaServerManager`.
   - Added dynamic `auto_vram_guard` + single-slot KV sizing (`-np 1`) to share the 8 GB RTX 3070 safely alongside sibling agents (`TITAN`), automatically tuning `-ngl` (`99`, partial offload, or `0`) based on `query_gpu_memory_mib()` without OOM or WDDM stall.
   - Acquired and benchmarked three permissively licensed open models alongside `omni-edu-pro-4b` (`Apache-2.0`): `qwen3-embedding-0.6b` (`Apache-2.0`), `phi-4-mini-instruct` (`MIT`), and `qwen3-8b` (`Apache-2.0`).

2. **Strictly Position-Free Intrinsic Difficulty Engine ([intrinsic_difficulty.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/intrinsic_difficulty.py))**:
   - Replaced `position_fraction` features with `INTRINSIC_FEATURE_NAMES` (36 pure content/AST/topic features) fused with SVD-compressed 1024-dim `Qwen3-Embedding-0.6B` representations in `EmbeddingIRTRegressor` (fitted strictly on `189` Dev 2023–2024 items, saved to [embedding_irt_v1.json](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/embedding_irt_v1.json)).
   - Added `IntrinsicCognitiveDecomposition` explicitly separating rote `computational_burden` from `conceptual_thinking_burden`, prerequisites, expected timing, and common failure points.
   - Verified empirically across `100` unseen 2025 VCE items (`67` fresh GM+SM + `33` MM) and a **10-seed position-randomization control audit**: `frontier_ensemble_qwen3-8b` achieved `Pearson r = +0.4173`, `Spearman rho = +0.4745`, `max_prediction_shift = 0.0` (while `position_only_baseline` collapsed from `r = +0.3419` to `-0.0034`).

3. **Teacher-Grade 10-Dimension & 5-Tier Pedagogy Evaluator ([pedagogy_evaluator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/pedagogy_evaluator.py))**:
   - Implemented `TeacherGradePedagogyEvaluator` scoring all 10 educational quality dimensions (`0.0–5.0`), classifying 5 instructional tiers (`InstructionalContextTier`), and decoupling `mathematically_valid` from `pedagogically_acceptable`.
   - Deterministic guards catch K–12 age/syllabus mismatches (`Year 7–10`), duplicate/absurd MC distractors, mark inflation (`6m` single arithmetic), under-marked multi-part problems, circular show-that prompts, non-CAS decimals, and bounded vs divergent PDFs (fixing `_BOUNDED_SUPPORT_RE` in [exam_evaluator.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/sophia/exam_evaluator.py) so `\Pr(X > 1)` does not false-trigger divergent PDF rejection).
   - Controlled 20-item competition showed `qwen3-8b_frontier_hybrid` reached **`100%` (`20/20`)** verdict accuracy and **`100%` (`8/8`)** valid-but-pedagogically-flawed rejection vs **`55%` / `0–12.5%`** across all three pure-LLM baselines.

4. **Real ATHENA <-> NEXUS Closed-Loop Exam Workshop & Runtime Routes ([closed_loop.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/frontier/closed_loop.py), [app.py](file:///D:/workshop/vce-math-intelligence/engine/src/mie/api/app.py))**:
   - Built `ClosedLoopExamWorkshop` executing read-only ATHENA `vce_pie` draft ingestion -> NEXUS math verification -> 10-dim & intrinsic difficulty audit -> ATHENA revision -> independent re-verification -> Student + Teacher printable Markdown & HTML exports.
   - Exposed `POST /v1/frontier/intrinsic-difficulty` and `POST /v1/frontier/evaluate-pedagogy` in FastAPI.

## 3. Consequences

- All Phase X artifacts remain isolated cleanly inside `engine/src/mie/frontier/`, maintaining Split v4, immutable CC1, untouched TITAN/ATHENA repositories, formal `0/10 BLOCKED`, `0` paid API calls, and **`Production Status: HOLD`**.
- Reverting `HEAD` (`git revert --no-commit HEAD`) cleanly restores Phase IX without schema or data loss.
