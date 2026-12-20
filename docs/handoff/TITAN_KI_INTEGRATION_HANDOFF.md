# TITAN → ATHENA / NEXUS: titan-ki v1 integration handoff

Status: proposed for Olympus adoption. Production HOLD. TITAN does not edit ATHENA or NEXUS
trees; this document is the request.

## 1. What replaces the current TITAN call

Olympus currently runs `TOPIC_RULES` from TITAN `index.html` at a pinned SHA and counts topics
over ATHENA's 36 authorised papers (`handoff.json` → `requests.TITAN.response_example`).
Its stated need was:

> Versioned cross-checked topic and mark profiles with unknown and default decisions separated.

titan-ki answers that directly and adds the rest of the knowledge layer:

| Olympus need | titan-ki call | notes |
|---|---|---|
| topic and mark profile | `get_exam_blueprint_priors {"subject":"MM","exam":"1"\|"2"}` | area shares by marks (part-level when part marks sum), `unmapped` kept separate, CI per metric, missing rate |
| unknown vs default | `missing[]` in every envelope; strata never pooled | commercial trials are a separate stratum |
| uncertainty flags | `quality.text_usable`, `link`, `confidence`, `method` on records | |
| source corrections / withdrawals | `data_version` changes; MANIFEST lists every input hash | |
| visual attestations | `get_visual_design_priors` (structure only) | no figure images |

## 2. How to pin it (same pattern as NEXUS)

```python
z = run(["git", "archive", "--format=zip", TITAN_SHA, "titan_ki"])
# extract to HOME/TITAN_SHA, then
run([sys.executable, "-I", "-B", "titan_ki/service.py", "get_exam_blueprint_priors"], cwd=HOME/TITAN_SHA, data=canonical(req))
```

The service verifies every data file against `data/MANIFEST.json` and refuses to serve on
mismatch (exit 2, `error.code = "integrity"`).

## 3. Calls ATHENA is expected to make when authoring a Methods paper

1. `get_curriculum_constraints {"subject":"MM","exam":"1","math_objects":[...]}` — scope and technology.
2. `get_exam_blueprint_priors {"subject":"MM","exam":"1","source_stratum":"vcaa_official","curriculum_era":"sd2023"}` — target structure.
3. `get_question_family_features {"subject":"MM","area_of_study":"VCE.MM.U34.AOS3","math_objects":["derivative","exponential"]}` — how real families combine objects and tasks.
4. `get_cognitive_structure {"item_ids":[...]}` — dependency patterns for multi-part design.
5. `get_visual_design_priors {"subject":"MM","exam":"2"}` — figure role and rate.
6. `get_misconception_patterns {"subject":"MM","math_objects":["inverse_function"]}` — distractor mechanisms.
7. `get_difficulty_evidence {"subject":"MM","exam":"2"}` — real facility by area/position (pass to NEXUS for prediction; TITAN does not predict).
8. `check_source_similarity {"text": <draft item>}` before release — near_duplicate means review.

## 4. Joint acceptance experiment (directive §12) — protocol

Fixed request and seed; ATHENA generates, TITAN scores structure, NEXUS checks mathematics.

- **A**: ATHENA without titan-ki inputs.
- **B**: ATHENA with the calls in §3 (VCAA stratum, sd2023).
- **C**: B with one controlled blueprint change (e.g. Calculus share forced to the commercial-trial mean, or figure share −50%).

Score each paper with `titan_ki/validate/blueprint_conformance.py` (structure JSON, no text) against
`bp:MM:E{n}:vcaa_official:sd2023`, plus `check_source_similarity` on every item.
Pre-registered outcomes: B has fewer metrics outside the observed VCAA range and a smaller
area-of-study L1 distance than A; C moves the controlled metric in the requested direction and
leaves the others within range. Changes only in logs, metadata or labels do not count.

Baseline already measured by TITAN (no ATHENA involvement): 12 commercial 2023+ Methods Exam 2
trials score 0–4 metrics outside the VCAA range (11 of 12 have ≥ 2), area L1 0.11–0.67.

## 5. What TITAN needs back

- ATHENA: the structure JSON (format in `blueprint_conformance.py`) for papers A/B/C and the titan-ki
  `data_version` it used; confirmation of the protocol before the run.
- NEXUS: nothing new; difficulty prediction should consume `get_difficulty_evidence` features
  (observed facility is the target, never a model label).
