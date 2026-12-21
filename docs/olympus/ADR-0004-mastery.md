# ADR-0004 — Mastery model (P4)

Status: accepted for development · Production: HOLD

## Decision

Mastery is first an **explainable Beta evidence accumulation per curriculum node**
(`olympus-mastery-beta/1`, `olympus_platform/mastery/model.py`). It does not start with BKT or
IRT, as the directive requires. Every estimate lists the evidence IDs, weights and marks behind
it.

- **Evidence:** a graded part contributes `awarded` successes and `available − awarded` failures
  to each of its curriculum nodes.
- **Weights:**
  - status: teacher-confirmed or overridden 1.0, machine-provisional 0.5, abstained 0;
  - mapping: first TITAN node 1.0, second 0.5;
  - recency: half-life 90 days.
- **Output:** the posterior mean of Beta(1 + s, 1 + f) with an 80% credible interval.
- **Levels:** secure ≥ 0.8, developing ≥ 0.6, emerging ≥ 0.4, otherwise not yet. Below 3 weighted
  marks the node is `insufficient_evidence` and no level is claimed.
- **Misconceptions:** diagnosis categories, accumulated per node with the same weights.
- **Rollup:** an evidence-weighted area-of-study view.
- **History:** estimates are stored as time-versioned `MasteryEstimate` records. Superseded
  submissions and teacher-rejected diagnoses are excluded.
- **Visibility:** students do not read raw mastery. They see it through teacher-released reports.
- **BKT/IRT:** `readiness()` keeps them off until there are at least 30 items with 200 or more
  responses each (2PL IRT) and at least 100 student-node sequences with 5 or more opportunities
  each (BKT).

**Known limits.** Curriculum mapping is rule-based (ADR-0002), so node estimates inherit its
errors. Teacher corrections to the mapping are the remedy; a teacher re-mapping endpoint comes
with the API (P8).

Tests: `olympus_platform/tests/test_mastery.py` (7).
