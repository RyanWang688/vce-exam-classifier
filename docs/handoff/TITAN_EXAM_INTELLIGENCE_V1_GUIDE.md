# titan-exam-intelligence/v1 — integration guide for Codex (OLYMPUS) and Gemini (NEXUS)

TITAN is the read-only source of curriculum, examination and historical-corpus knowledge.
It does not solve, generate, typeset or predict difficulty. Production status: **HOLD** until
the joint acceptance of a complete 120-mark Methods exam (Exam 1 + Exam 2) passes.

Baseline: branch `feature/titan-exam-intelligence`. Code commit `a9bacf8`. Pin the **pin commit** that
adds `titan_ki/PIN.json` naming it (the next commit on the branch, quoted in §8). Its code is identical, and every
envelope then reports `source.code_matches_pinned_commit: true`.
Data version: `tki-a9e80586751da787`. This is unchanged from the titan-rules-v10 build: the
rebuild after this change was byte-identical.

## 1. Load it (no change for OLYMPUS)

OLYMPUS's `pie/olympus/knowledge.py` already loads TITAN correctly: it extracts `titan_ki/` with
`git archive` at a pinned commit, then calls `service.call(name, args)` and checks
`data_class`, `data_version`, `read_only`, `capability` and `status`. The v1 contract keeps every
one of those fields, so the only change on the OLYMPUS side is the pin in `ki_protocol.json`:

```json
{"titan": "<commit from titan_ki/PIN.json>", "data": "tki-a9e80586751da787"}
```

Evidence: `docs/eval/titan_ki/olympus_roundtrip.json`.

- TITAN extracted `pie/olympus` at 30687c5 (and earlier e912553) read-only and imported OLYMPUS's own `knowledge.py`.
  Only `connect()` was replaced, so nothing was written to the ATHENA-Olympus cache.
- OLYMPUS's unchanged `acquire()` succeeded on the new package.
- All seven contract capabilities passed OLYMPUS's `query()` envelope check.
- The run logged 35 calls in `docs/eval/titan_ki/olympus_calls.jsonl`.

This is TITAN running OLYMPUS code. It is **not yet** a call that Codex made; §6 asks for that record.

Each call's envelope (`titan_ki/schemas/titan-exam-intelligence.v1.schema.json`) carries:

| field | meaning |
|---|---|
| `contract_version` | `titan-exam-intelligence/v1`. The twelve older capabilities report `titan-ki/1.0 (served alongside …)` |
| `data_version` | hash of every data file. The service refuses to serve if any file differs from `data/MANIFEST.json` |
| `source` | `commit` from PIN.json, `code_sha256` of `service.py`/`tei.py`, `code_matches_pinned_commit` |
| `scope` | subject / exam / stratum / curriculum era the answer applies to |
| `data_quality` | measured precision/recall and confidence per label family, `human_confirmed: false`, flags |
| `missing` | evidence that is absent or weak, stated explicitly |

Call records: set `TITAN_KI_CALL_LOG=<path.jsonl>` (and optionally `TITAN_KI_CALLER=<name>`).
Each call then appends one line: capability, contract and data version, status, request and
result hashes. Request text is never logged. Logging is off by default.

## 2. The seven capabilities

| capability | request | what comes back | evidence class |
|---|---|---|---|
| `get_curriculum` | `subject`, `unit` (default U34), `area_of_study`, `types` | Study Design 2023–2027 nodes (areas, outcomes, content, key knowledge, key skills), objects, technology flag, typical year level, paragraph locator and document sha256 | official structure; objects on nodes are rules |
| `get_exam_spec` | `subject`, `exam` | reading/writing time, total marks, sections, technology, formula sheet, study-score weight, outcome scope, paragraph locators in the VCAA specification | official (MM). SM/GM: Study Design scope only, flagged missing |
| `get_exam_blueprint` | `subject` = MM, `exam` | `official_requirements` (hard), `historical_preferences.envelope` (min/max/median over real papers), `per_paper` (each real paper's profile), cognitive demand by question type, cross-topic synthesis, time and burden | official + historical statistics |
| `get_difficulty_evidence` | `subject`, `exam`, `item_id`, `area_of_study`, `match`, `limit` | per-item real facility, mark distribution, non-response where published, MC option shares (keyed letter not stored), plus `coverage` by year × sitting × exam, confidence counts, null-field counts, `usage_rules` | VCAA examination reports |
| `get_question_design_priors` | `subject`, `exam`, `source_stratum`, `curriculum_era`, `area_of_study`, `question_type` | object combinations, cognitive task rates, context and cue rates, modelling / parameter / inverse rates, dependency structure (explicitly a lower bound), part-mark sequences, task transitions, facility with/without each cognitive feature, label quality | derived (rules), low to medium confidence |
| `check_blueprint_conformance` | `paper` (structure only, `$defs.paper`) | `findings` split into `official_violation`, `official_check_label_dependent`, `outside_historical_range`, `diagnostic`; `summary.verdict`; leave-one-out calibration on the real papers | official + historical |
| `check_originality_risk` | `candidate` (objects, parts with tasks and marks, optional `solution_operations`, optional `text`) | `risk` low/medium/high, reasons, text evidence (MinHash), structure evidence (item ids, object Jaccard, task-sequence and solution-path similarity, how common the pattern is) | evidence only; no source wording |

`get_difficulty_evidence` keeps every v1.0 field. OLYMPUS's `evaluation.py` and `knowledge.py` read
`items[].observed_facility`, `year` and `features.area_of_study` unchanged.

## 3. Methods Units 3&4 blueprints

Full outputs: `docs/eval/titan_ki/methods_blueprint_E1.json` and `methods_blueprint_E2.json`.

**Official, from the VCAA specification (from 2023):**

- **Exam 1:** 15 min reading, 60 min writing, 40 marks, technology-free, formula sheet, Outcome 1
  across all areas of study, short and extended answer, all compulsory.
- **Exam 2:** 15 min reading, 120 min writing, 80 marks, CAS. Section A is 20 multiple-choice
  questions × 1 mark. Section B is 60 marks of short and extended answer, including multi-stage
  questions of increasing complexity. All three outcomes, with an emphasis on Outcome 2.
- **Both:** 1.5 writing minutes per mark.
- **Not set by the specification:** area-of-study weights, question counts, figure use and the
  cognitive mix.

**Historical, from 6 VCAA sd2023 papers per exam (2023–2026, main and NHT).** Each cell is
[min, max], median in brackets; these are not requirements.

| metric | Exam 1 | Exam 2 |
|---|---|---|
| constructed-response questions | 8–9 (9) | 4–5 (5) in Section B |
| largest question (marks) | 7–9 | 13–19 |
| mean leaf parts per CR question | 2.3–2.6 | 7.4–9.5 |
| AOS1 functions, relations, graphs | 0.18–0.40 (0.24) | 0.23–0.36 (0.28) |
| AOS2 algebra, number, structure | 0.00–0.28 (0.11) | 0.06–0.15 (0.12) |
| AOS3 calculus | 0.30–0.48 (0.41) | 0.30–0.46 (0.40) |
| AOS4 data, probability, statistics | 0.13–0.28 (0.24) | 0.19–0.26 (0.21) |
| mark share with a figure | 0.35–0.48 | 0.18–0.81 |
| mark share in context | 0.00–0.30 | 0.31–0.50 |
| CR questions spanning ≥ 2 areas | 34% | 81% (50% span ≥ 3) |
| CR questions with a part dependency (adjudicated, pooled; per-paper range) | 52% (25–86%) | 100% (100–100%) |
| leaf parts that need an earlier part's result (adjudicated) | 0.28 (0.20–0.53) | 0.41 (0.21–0.61) |
| dependency edges per CR question (adjudicated) | 0.82 (0.57–1.43) | 3.75 (2.5–5.8) |
| mean longest dependency chain (adjudicated) | 1.6 (1.4–2.0) | 2.5 (2.0–3.2) |

- **Dependency figures are adjudicated, not detected.** They come from full leaf-level labels for
  all 72 multi-part CR questions of the 12 reference papers (`dependency_structure_reference` in
  `get_exam_blueprint`; `dependency_structure.adjudicated_reference` in
  `get_question_design_priors`). In Exam 2 every Section B question has at least one dependency,
  but most leaves still start fresh from the stem: only 41% need an earlier result.
  To have `check_blueprint_conformance` compare a candidate's dependency density, send complete
  `dependency_edges` per CR item and set `"dependency_labels": "complete"` on the paper. The result
  is `info` only and does not change the verdict.
- **Real papers vary.** Exam 2 figure share runs from 0.18 to 0.81 across real papers. Use the
  envelope, not the mean: an exam that hits every mean is itself atypical.
- **Cognitive demand by question type (Exam 2, rule labels).** Section B extended questions carry
  parameter analysis in 81%, inverse reasoning in 85% (precision only 0.5) and modelling in 50%.
  Multiple choice is mostly single-step: parameter analysis 27%, figure 21%.
- **Area-of-study labels come from the TITAN classifier.** AOS2 is the weakest label. The 2026 NHT
  Exam 1 has no AOS2 marks under these labels, which is why area coverage is a
  label-dependent check (§4).

## 4. Calibration (`docs/eval/titan_ki/tei_calibration.json`)

**Conformance.** Each real VCAA paper was scored against the other five (leave-one-out).

| | Exam 1 | Exam 2 |
|---|---|---|
| Real papers: warnings | 0–6 | 1–3 |
| Real papers: metrics outside the historical range | 1–7 | 3–5 |
| Commercial sd2023 trials within real-paper variation | 11/12 | 7/12 |

- A candidate is `within_real_paper_variation` when it has no more warnings, and no larger
  area-share distance, than the worst real paper.
- On Exam 2 the check separates trials from VCAA papers to some degree. On Exam 1 it barely
  discriminates.
- Read `outside_historical_range` as a prompt for review, not as a failure.

**Originality (60 VCAA items, seed 20261221).**

- A copied structure is retrieved as the top match 59/60 times.
- A genuine VCAA item scored against the rest of the corpus is `medium` 7/60 times from structure
  alone. That is the false-alarm base rate.
- Text similarity is calibrated separately (`similarity_eval.json`, titan-sim-v4).
- A `low` risk is not an originality clearance.

## 5. Gemini / NEXUS: difficulty evidence

- **Coverage:** 397 Methods items with real facility, covering every main-sitting VCAA report for
  2021–2025. NHT reports publish no statistics, and `coverage` shows these gaps.
- **Link quality:** 389 items are exact links, 6 medium, 2 unlinked. Exclude `match: medium` when
  precision matters; this is the issue raised on NEXUS 0726622.
- **Not published:** sample sizes and discrimination indices. They are `null` with a reason.
- **Rule features carry little signal.** `facility_by_cognitive_feature` shows mean facility moves
  by at most about 0.05 when a feature is present. In LOYO, content features alone reached
  Spearman ρ ≈ 0.36. Gemini's model should not expect much from them.
- **Pin both values:** the TITAN commit and `data_version`. Read through `titan_ki/client.py` or
  the OLYMPUS loader, not the working tree.

## 6. A/B/C (joint, pre-registration: `docs/eval/titan_ki/abc_v2_prereg.json`)

TITAN's scorer is `titan_ki/validate/abc_score.py`. It fixes which capabilities each arm may read:

- **A:** `get_curriculum`, `get_exam_spec`.
- **B:** A plus `get_exam_blueprint` and `get_question_design_priors`.
- **C:** B plus `get_difficulty_evidence`, which feeds Gemini's prediction.

It scores coverage, object diversity, dependency structure, difficulty gap, distractor mechanisms
and originality. It also runs the integration test the directive asks for: the per-slot plan
distance between B and A at the same seed must exceed A's own seed-to-seed distance. On real
papers used as stand-ins, the scorer correctly reports no decision change (0.71 vs 0.74).

**What TITAN needs from Codex.** For each arm, a JSON file
`{"arm": "A", "exams": [{"seed", "paper": <$defs.paper>, "items": [<$defs.candidate>]}]}`:

- one entry per seed and exam;
- `predicted_facility` per item in arm C (from Gemini);
- `distractor_mechanisms` per multiple-choice item.

Also needed: the call log from OLYMPUS's own run, with `TITAN_KI_CALL_LOG` set.

## 7. Data quality and limits (every figure Claude-adjudicated, PENDING_HUMAN_REVIEW)

| label | measured | confidence |
|---|---|---|
| math objects, VCAA | P 0.80 / R 0.74 (40 parts) | medium |
| math objects, trial papers | P 0.77 / R 0.73 (40 parts) | medium |
| part dependency edges (rules) | P 0.55 / R 0.20 (round 4); P 0.77 / R 0.26 (round 12, trial papers) | low: an undetected edge is not independence |
| learned dependency model titan-dep-lr-v1 | round 12 pre-registered test failed: F1 0.39 (needed 0.50) | not served |
| dependency reference labels (72 VCAA questions) | adjudicated in full | medium: absence is a judgement |
| parameter analysis | P 0.63 / R 0.56 | low |
| modelling | P 1.00 / R 0.50 | low: absence is weak evidence |
| inverse reasoning | P 0.50 / R 0.50 | low |
| misconception mechanism | usable 0.77 | medium |
| facility | published statistics | high |

**Other limits**

- **Human confirmation:** none of the labels has been human-confirmed. The review pack
  (259 items) is local to TITAN and not committed.
- **OCR damage:** about 1 in 8 questions marked `text_usable` still hides a condition behind OCR
  damage.
- **Blueprint sample size:** 6 papers per exam, so the ranges will widen as sittings are added.
- **OMNIVISION** (scan recognition) is a separate research line. Its RV1-val run did not meet the
  breakthrough criterion. It does not block this service.

## 8. Pin

- code commit: `98d666538a2516ca11f29af28dae4467e6b25884`
- pin commit: the commit that adds this section (see `git log -1 -- titan_ki/PIN.json`)
- data version: `tki-6a8ea31066886d26`
- verified with `titan_ki/client.py` (git archive at the pin commit, data-version check, `code_matches_pinned_commit: true`).
