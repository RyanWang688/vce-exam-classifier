# ADR-004: Structured Versioned Memory DAG with Human Governance Gate

## Status
Accepted

## Context
Currently `DEFAULT_SPEC` is stored as a single flat Markdown text blob. Feedback clustering sends raw rejections to Gemini (`suggestFromFeedback`) to rewrite the entire spec, risking silent deletion of existing rules, unbounded prompt growth, and unreviewed AI rule injection.

## Decision
Replace flat-text spec rewriting with `PersistentMemoryEngine`:
- Rules are structured records (`rule_id`, `scope`, `subject`, `topic`, `question_type`, `priority`, `polarity`, `conflict_key`, `version`, `status`).
- AI-synthesized rules from failure clusters enter `DRAFT_PROPOSED` only and **cannot** become `ACTIVE_APPROVED` without an explicit human `reviewer_id` and conflict check.
- `compile_generation_context` selects only matching active rules, top-K diverse exemplars, and top-3 topic failure anti-patterns within a strict token budget (`max_tokens=1500`), cached in memory (`P95 <= 50ms`).

## Consequences
- 100% rule-version traceability (`rule_id@vN`) on every generated question.
- Bidirectional export to Markdown `specs` record maintains compatibility with `index.html` / `VceSpecs`.
