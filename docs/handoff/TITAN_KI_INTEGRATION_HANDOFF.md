# TITAN → ATHENA / NEXUS: titan-ki v1 integration handoff

> Superseded for integration by `docs/handoff/TITAN_EXAM_INTELLIGENCE_V1_GUIDE.md` (contract titan-exam-intelligence/v1). This file keeps the round-2 history.

Status: titan-ki v1 accepted as the knowledge-service integration baseline (c0a6d3e). This
document is the delivery for round 2. Production HOLD. TITAN does not edit ATHENA or NEXUS
trees; every change on their side below is a request.

## 1. ATHENA: load it

**Pin.** `titan_ki/PIN.json` names the commit and `data_version` to use. Load with the pinned client
(standard library, the same `git archive` pattern Olympus uses for NEXUS):

```python
sys.path.insert(0, "<extracted titan_ki dir>")   # or copy titan_ki/client.py
from client import TitanKI
titan = TitanKI(repo=".", commit=PIN["commit"], data_version=PIN["data_version"])
env = titan.call("get_exam_blueprint_priors", {"subject": "MM", "exam": "2",
                                                "source_stratum": "vcaa_official", "curriculum_era": "sd2023"})
```

The client refuses to answer when the data version differs from the pin, and the service itself
refuses to serve when any data file differs from `data/MANIFEST.json`.

**Contract.** `titan_ki/schemas/titan-ki.v1.schema.json` (envelope + every request);
`titan_ki/examples/*.json` (one real request/response per capability, trimmed).
Every envelope: `api_version`, `data_version`, `data_class`, `missing`, `provenance`, `read_only`.

**12 capabilities.** The 11 from v1 plus `suggest_question_structures` (section 4).

## 2. What TITAN measured on ATHENA's ten Methods papers (batch methods-01)

Only `exam1-student.typ` / `exam2-student.typ` were read; teacher, response, reference and edition
files were not opened for content (edition.json was read only for its `knowledge` block in section 3).
Full metrics: `docs/eval/titan_ki/athena_methods01_eval.json`.

| check | result |
|---|---|
| historical similarity (320 items vs authorised Dev) | 0 near-duplicates, 20 "similar" (two short MC families: composition, chord gradient), 300 no close match |
| within-paper repetition | 0 near-duplicate pairs |
| across the ten papers | 78% of items share a number-normalised template with all ten seeds; Section B and Exam 1 questions are the same context and wording with new numbers (same-position similarity 0.79–1.0); all ten papers have identical part and mark structure |
| area of study (manual labels, Claude) | all ten papers inside the VCAA sd2023 range on all four areas, both exams |
| outside the VCAA range (all ten papers) | Exam 1: 7 questions (VCAA 8–9), figure marks 10% (35–48%), multi-step marks 15% (45–78%), parameter marks 35% (0–8%), reasoning marks 15% (20–30%). Exam 2: 23 leaf parts (35–40), figure marks 12.5% (18–81%), context marks 64% (19–49%), multi-step marks 75% (14–56%) |

TITAN's own topic rules agree with the manual area labels on only 54% of ATHENA leaf items
(Typst wording); the conformance above therefore uses manual labels.

## 3. A/B/C result and the change ATHENA needs

`docs/eval/titan_ki/abc_experiment.json` runs ATHENA's pinned Section A builder
(`pie/olympus/choices.py` at 8b9f456, extracted read-only) on the ten seeds with:
A no TITAN, A0 the TITAN v0 counts Olympus used, B titan-ki v1 VCAA blueprint, C B with Calculus halved.

Result: identical family sets and area shares in every arm (Functions 25%, Algebra 15%, Calculus 25%,
Probability/Statistics 35%; L1 0.217 to VCAA Section A, n=120 VCAA items). Only item order moved
(C pushes Calculus from mean position 7.9 to 10.0). `build()` includes every family exactly once and
uses TITAN weights only to sort; Exam 1 and Section B take no TITAN input. **TITAN input cannot
improve distribution, structure or originality until ATHENA consumes it.** No improvement is claimed.

Requested ATHENA changes (smallest first; ATHENA owns the design):

1. Section A: allocate the 20 items by `aos_mark_share` from `get_exam_blueprint_priors`
   (largest-remainder rounding), then pick families within each area, instead of one of each family.
2. Section B / Exam 1: before writing each question call `suggest_question_structures` with the
   area, `exclude_combination_ids` of structures already used in this paper and in earlier seeds,
   and use the returned object combination, part-mark profile and dependency types.
3. Seeds: vary context and structure across seeds, not only numbers; check with
   `check_source_similarity` and TITAN's batch evaluator (section 2).
4. Targets from section 2: more figure-bearing marks, more 3-mark parts in Exam 1, fewer
   context marks and more parts in Exam 2.

Re-run protocol (unchanged, pre-registered): same seeds, arms A/B/C, score with
`titan_ki/validate/athena_eval.py` (+ manual area labels) and `abc_experiment.py`. Success = B has fewer
metrics outside the VCAA range and smaller area L1 than A; C moves the controlled metric only.

## 4. Structure retrieval (`suggest_question_structures`)

Returns attested combinations of mathematical objects × context × figure from real Dev items, each
with up to three structures (part-mark sequence, task per part, dependency types, cognitive features),
attestation counts by source stratum (`vcaa_attested`), years and example item ids — never wording.
Ranking: attestation (VCAA weighted) traded against object overlap with picks and exclusions
(maximal marginal relevance, `diversity` 0–1). Pass back `combination_id` / `structure_id` /
`exclude_object_sets` to get different structures next time. Labels are titan-rules heuristics
(section 7).

Capacity check (`titan_ki/validate/structure_capacity.py`, `docs/eval/titan_ki/structure_capacity.json`):
the loop above, run for 20 seeds × 13 long-form questions (Exam 1 + Exam 2 Section B, split by area as in
the VCAA blueprint), never ran short and never repeated a combination; 69–100% of picks per seed were
VCAA-attested (others come from trial papers). Object overlap with the most similar earlier pick in the same
exam and area rises from 0.04 (seed 1) to about 0.6 by seed 4 and stays there: the object vocabulary is
finite, so later seeds vary context, figure and part structure more than topic.

## 5. NEXUS: difficulty records

`titan_ki/exports/nexus_mm_difficulty_v1.json` (regenerate with `make_nexus_export.py`):
all 397 Methods records from VCAA reports 2021–2025, grouped by match quality:

| match | n | meaning |
|---|---|---|
| exact | 389 | report label found in the Dev parse and parsed part marks equal the report maximum |
| medium | 6 | report part mapped to its parent because the parse merged sub-parts |
| none | 2 | no Dev item with this label (parse gap); statistics kept |

Per record: `observed_facility` (distribution mean / max when the distribution is complete, keyed share
for MC), `facility_from_distribution`, `facility_from_official_mean`, `official_mean_mark`,
`mean_from_distribution`, `rounding_bound`, `within_rounding`, `mark_distribution_pct`, `pct_sum`, MC distractor
shares (no option letters), `sample_size`/`observed_discrimination` null with reasons, features, locator.

Rounding check: published averages are rounded to 0.1 and percentages to 1. For 297 Methods
constructed-response items the distribution mean and the official average differ by up to 0.076 marks;
19 differ by more than rounding can explain, all with the official average higher. Both values are kept;
the cause is not determinable from published figures. Train on `exact`; never replace observed facility
with a model label; item position is not difficulty.

### 5a. Review of NEXUS f7cced1 (`engine/benchmarks/bench_titan_ki_loyo_difficulty.py`)

TITAN read the benchmark on `origin/feature/convergence-final-integration` (no NEXUS file was changed).
The leakage controls are right (no report statistic as a feature, fold-only standardisation). Two problems:

1. **Unpinned input.** It reads `D:\workshop\vce-titan-ei\titan_ki\data\difficulty_evidence.json`, a working
   tree that changes between builds. Load the export (or the service) at the commit and `data_version` in
   `titan_ki/PIN.json`; record `data_version` in the benchmark report.
2. **Most TITAN features are dropped.** It keeps only scalar entries of `features`, which leaves two columns
   (`has_figure`, `dependency_in_degree`); objects, tasks, area and cognitive flags are lists/dicts and are
   discarded. The export now carries `features_flat` (one-hot objects, tasks, area, cognitive flags, counts;
   column list in `features_flat_columns`), all computed from question content only.

Same protocol (ridge λ 25, leave one year out, clip 0.05–0.95), `match=exact`, n=389
(`docs/eval/titan_ki/difficulty_loyo.json`, `titan_ki/validate/difficulty_loyo.py`):

| features | Pearson r | Spearman ρ | MAE |
|---|---|---|---|
| mean only | −0.16 | −0.15 | 0.183 |
| what the benchmark currently gets (max mark + 2 scalars) | 0.24 | 0.18 | 0.176 |
| `features_flat` | 0.37 | 0.36 | 0.172 |
| `features_flat`, constructed response only (n=289) | 0.36 | 0.38 | 0.185 |
| `features_flat`, multiple choice only (n=100) | −0.02 | −0.06 | 0.169 |

Content labels carry some signal for constructed response and none for multiple choice. These are
rule labels on population statistics with ~80 items per fold; this is a signal check, not a model.

### 5b. Review of NEXUS 0726622 (`engine/benchmarks/bench_titan_ki_loyo_v2.py`)

TITAN re-ran an unmodified copy of the script (output redirected to a scratch folder; nothing in the NEXUS
worktree was touched) on data `tki-63d561c21be6798b`. LOYO Spearman ρ:

| subset | position only | content only | content + position + exam |
|---|---|---|---|
| multiple choice (n=100) | **0.56** | −0.11 | 0.39 |
| Exam 1 written (n=109) | 0.43 | 0.36 | 0.39 |
| Exam 2 extended response (n=186) | 0.24 | **0.51** | **0.53** |
| all (n=395) | 0.25 | 0.34 | **0.48** |

What v2 fixes: all nested features are now used, vocabularies and scaling are fitted inside each fold, MC is
identified properly, and the two items without features are listed.

Still open:
1. **Unpinned read.** The script reads `D:\workshop\vce-titan-ei\titan_ki\data` directly. That folder
   changed three times tonight (v5, v6, v7), so the same script gives different numbers depending on when it
   runs. It records the SHA-256, which makes the run traceable but not reproducible. Use `titan_ki/client.py`
   with the commit and data version in `titan_ki/PIN.json`.
2. **Multiple choice overfits.** With 60 features on 100 items, content + position (0.39) is worse than
   position alone (0.56). For multiple choice, report position only, or use a much smaller feature set.
3. **Six medium-confidence links are included** (`match == "medium"`). Either drop them or
   report n with and without them.
4. Content carries real signal only for Exam 2 extended response (0.51). This is a signal test, not a
   difficulty model; it should not be used to set difficulty labels on new items.

## 6. What TITAN needs back

- ATHENA: confirmation of the pin, the changes in section 3 (or a reason they do not fit), then the A/B/C
  papers (student files) for scoring.
- NEXUS: confirmation the export format fits the difficulty model input.

## 7. Known limits (independent test, seed 5202, Claude-adjudicated, not human gold)

dependency edges precision 0.53 / recall 0.47; part objects 0.81 / 0.78; cognitive features precision 1.0,
recall 0.29–0.67; 4 of 40 sampled parts were garbled OCR that passed the text filter. Details:
`docs/eval/titan_ki/validation.json`.

Round 3 (titan-rules-v4, test seed 6202, 15 questions, 29 true edges): dependency precision 0.64 /
recall 0.24 (F1 0.35), below round 2; the pre-registered criterion failed. Treat a missing dependency edge as
unknown. Parts now carry `text_usable` (part-level readability): on 60 test parts recall 0.6 for unreadable
parts, 96% precision for parts marked usable, no better than the question-level filter.

Round 4 (titan-rules-v5, test seed 7202, 20 questions, 30 true edges): precision 0.55 / recall 0.20 (F1 0.29),
the same as v4 on that sample. Rule tuning for dependency edges is stopped; data ships with v5. Fresh
re-test of objects and cognitive features (seed 6303): objects precision 0.69 / recall 0.66; meaning-dependent
features (parameter analysis, modelling, inverse reasoning) recall 0.2–0.25. Numbers in this document are for
data version `tki-5975196e91813328` (titan-rules-v6: object vocabulary v6 measured on fresh parts, precision 0.80 / recall 0.74).

Readability (round 7): among questions marked `text_usable`, about 1 in 8 still hides a condition behind
OCR damage (5/40 in a random check). A stricter stem rule failed its test (25/40 precision) and is not applied;
`quality.stem_damaged` is an informational flag. Data version at that point: `tki-63d561c21be6798b`; see `titan_ki/PIN.json` for the current one.

Cognitive flags (round 8, titan-rules-v8, 30 fresh constructed-response questions including trial papers):
parameter analysis precision 0.82 / recall 1.00, modelling 0.60 / 0.50, inverse reasoning 1.00 / 0.47
(were 0.67/0.29, 0/0, 1.00/0.33). These flags feed `features_flat`; NEXUS should re-run its benchmark on the new pin.
Round 9 (titan-rules-v9, another 30 fresh questions): parameter 0.63 / 0.56, modelling 1.00 / 0.50, inverse
reasoning 0.50 / 0.50. The pre-registered precision bar for inverse reasoning (0.8) was not met; v9 is kept
because it is no worse than v8 on that sample. Across rounds 8 and 9 the cognitive flags are rough signals
(30-question samples), not labels.

Objects on trial papers (rounds 10–11, 80 fresh parts): precision 0.71–0.77, recall 0.65–0.73 (titan-rules-v10).
LOYO numbers in §5a move by ±0.02 between rule versions; treat differences of that size as noise.
