# Future training-data export format (olympus-train-export/1) — defined, not used

Nothing is exported today. Fine-tuning is not a precondition for launch.

## Conditions for any export

Every condition below must hold:

1. **Consent.** The student, or a guardian, gave `external_training` consent. It is checked through
   `Store.external_payload(..., purpose="training")`.
2. **Teacher-confirmed labels.** Only records whose status is `TEACHER_CONFIRMED` or `TEACHER_OVERRIDDEN` are
   included. Provisional machine marks are never training labels.
3. **De-identification.** Pseudonymous ids only. No names or schools, and every page has its name band blanked.
4. **Allowed sources.** No protected or sealed examination content: only OLYMPUS-original items or
   teacher-authored items with rights.
5. **Separate scope.** Simulated students and synthetic handwriting are exported to a separate, labelled
   dataset, or not at all.

## Records (JSON Lines, one file per task)

```jsonc
// handwriting_read.jsonl: page image -> transcription (labels from teacher corrections)
{"schema": "olympus-train-export/1", "task": "handwriting_read", "page_sha256": "…", "media_type": "image/jpeg",
 "expected_parts": ["1a", "1b"], "target": {"parts": [{"question": "1", "part": "a", "lines": ["…"], "final_answer": "…"}]},
 "label_source": "teacher", "consent_id": "…", "synthetic": false}

// step_marking.jsonl: rubric + working -> criterion marks with evidence lines
{"schema": "olympus-train-export/1", "task": "step_marking", "item_id": "…", "rubric": [{"criterion": "…", "marks": 1}],
 "student_lines": ["…"], "target": {"criteria": [{"criterion": "…", "awarded": 1, "evidence_line": "…"}]},
 "label_source": "teacher", "consent_id": "…"}

// diagnosis.jsonl: working + lost marks -> error categories with evidence
{"schema": "olympus-train-export/1", "task": "diagnosis", "item_id": "…", "student_lines": ["…"],
 "target": {"causes": [{"category": "sign_error", "evidence_line": "…"}]}, "label_source": "teacher", "consent_id": "…"}

// authoring.jsonl: blueprint slot -> accepted item (OLYMPUS-original only, after teacher certification)
{"schema": "olympus-train-export/1", "task": "authoring", "slot": {"…": "…"}, "target": {"item": {"…": "…"}},
 "certified_by": "teacher-id", "difficulty_certified": 3}
```

## Manifest

Each export ships `manifest.json` with:

- counts per task;
- consent ids;
- the time window;
- the platform commit;
- the sha256 of every file.

Every export is recorded in the audit chain.
