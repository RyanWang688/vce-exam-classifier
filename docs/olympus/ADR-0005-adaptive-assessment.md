# ADR-0005 — Adaptive and diagnostic assessment (P5)

Status: accepted for development · Production: HOLD

## Decision

`olympus_platform/adaptive` assembles quizzes from the school's **item bank**: questions of exam or
practice assessments a teacher has REVIEWED or PUBLISHED. Quizzes are never re-used as bank
sources. Whole questions are copied, with namespaced IDs and their part dependencies rewritten,
so context and dependencies stay intact. Every quiz is created as a DRAFT and passes the same
teacher review and publish gate as an exam.

- **One quiz per student, in two blocks:**
  - Common block: identical bank items for the whole class, tagged with one `common_block` ID so
    class results can be analysed separately and compared over time.
  - Personal block: picked for that student only.
  - Students never see each other's personal items.
- **Common block selection:** the class's weakest nodes (mean of the students' estimates), at
  most one question per node.
- **Personal block selection:** need = Σ over the question's nodes of (1 − estimate). Nodes with
  insufficient evidence count 0.6, to probe unexplored skills.
  - Weighted toward auto-markable items with trusted keys, for fast feedback.
  - Difficulty follows the node's level: not_yet → short, emerging/developing → standard,
    secure → stretch.
  - At most two questions per node; seen items excluded; a minimum need of 0.25, so no filler
    from mastered skills.
- **Generation requests:** when a weak node has no unseen reviewed item, the plan returns a
  generation request for the teacher to approve. The API (P8) routes it to the OLYMPUS generator.
- **Diagnostic quiz for a new student:** one short, auto-markable question per area of study,
  within a marks budget.
- **Determinism:** ties are broken by SHA-256 of seed and item, so the same inputs give the same
  quiz.

Tests: `olympus_platform/tests/test_adaptive.py` (4).
