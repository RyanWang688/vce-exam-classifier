# titan-ki — TITAN Exam Knowledge Service (API 1.1, contract titan-exam-intelligence/v1, read-only)

TITAN's knowledge infrastructure for the three-engine platform. It tells ATHENA and NEXUS
what VCE mathematics examines, how real papers are structured, where students actually lose
marks, and whether a candidate item is too close to an existing source — as versioned,
machine-readable, text-free evidence.

Production status: **HOLD**.

## Call it

```powershell
# list capabilities
python -I -B titan_ki/service.py
# JSON request on stdin, JSON envelope on stdout, exit 0 ok / 2 error
'{"subject":"MM","exam":"2"}' | python -I -B titan_ki/service.py get_exam_blueprint_priors
```

```python
from titan_ki.service import call
env = call("get_difficulty_evidence", {"subject": "MM", "exam": "1"})
```

Standard library only (Python 3.11+). No fixed paths: data is read from `titan_ki/data`
or `$TITAN_KI_DATA`. Pin a commit and data version (`PIN.json`) and load through
`titan_ki/client.py`, which extracts with `git archive` and refuses a data-version mismatch.

## Contract: titan-exam-intelligence/v1

Seven capabilities form the OLYMPUS contract (`titan_ki/tei.py`, schema
`titan_ki/schemas/titan-exam-intelligence.v1.schema.json`, guide
`docs/handoff/TITAN_EXAM_INTELLIGENCE_V1_GUIDE.md`):

| capability | what it returns |
|---|---|
| `get_curriculum` | Study Design nodes, key knowledge and skills, typical year level, paragraph locators |
| `get_exam_spec` | official exam specification: time, marks, sections, technology, formula sheet |
| `get_exam_blueprint` | official hard requirements kept apart from historical preferences, with every real paper's profile |
| `get_difficulty_evidence` | real facility (v1.0 fields kept) plus coverage, confidence and usage rules |
| `get_question_design_priors` | object combinations, cognitive tasks, context, dependency structure (lower bound), label quality |
| `check_blueprint_conformance` | official violations vs outside-historical-range findings, calibrated on real papers |
| `check_originality_risk` | text + structure + solution-path closeness to real items; evidence only |

Every envelope adds `contract_version`, `source` (pinned commit and code hashes), `scope` and
`data_quality` (measured precision/recall, `human_confirmed: false`) to the v1.0 fields.
`TITAN_KI_CALL_LOG=<file.jsonl>` records each call (hashes only, no request text).

## Capabilities (v1.0, still served)

| capability | what it returns | evidence class |
|---|---|---|
| `get_curriculum_graph` | VCAA Study Design 2023–2027 nodes (MM/SM/GM, Units 1–4), containment edges, rule-derived prerequisite candidates, historical profile | official structure; derived edges are rules |
| `get_curriculum_constraints` | exam scope (technology, outcomes, marks, time), by-hand vs technology skills, in-scope check for mathematical objects | official |
| `get_exam_blueprint_priors` | paper-level distributions with bootstrap CIs, stratified by source (VCAA / commercial / school) and curriculum era | derived from Dev parses |
| `get_question_family_features` | object combinations, task verbs, cognitive-feature rates, figure and dependency rates for a family | derived (rules) |
| `get_cognitive_structure` | per item: objects, tasks, cues, cognitive features, computable part dependency graph, curriculum candidates | derived (rules) |
| `get_visual_design_priors` | figure rates and roles by area of study, essential vs response-space | derived (rules) |
| `get_difficulty_evidence` | real VCAA facility, mean mark, mark distribution, MC distractor shares per item | VCAA examination reports |
| `get_misconception_patterns` | error mechanisms from report statements, by object/area, with distractor attraction | VCAA reports + rules |
| `get_marking_patterns` | marks by task verb, modal partial-credit patterns | derived + reports |
| `check_source_similarity` | near-duplicate / similar / no match against authorised Dev items | MinHash fingerprints |
| `suggest_question_structures` | diverse attested object combinations with part-mark sequences, tasks and dependency types; pass back used ids to get different ones | derived (rules) |
| `get_provenance` | data version, input hashes, code hashes, per-item paper metadata | manifest |

Every response is an envelope with `api_version`, `data_version`, `data_class`
(`real_derived` or `test_fixture`), `missing` (explicitly absent or weak evidence) and
`provenance`. Schema: `titan_ki/schemas/titan-ki.v1.schema.json`. Examples:
`titan_ki/examples/`.

## What it never returns

Question text, figures, answers, marking-guide content, report wording or correct-answer
letters. Similarity queries are fingerprinted in memory and the text is not echoed.
Tests enforce the key-level policy over every data file.

## Rebuild

```powershell
python -I -B titan_ki/build/build_all.py --sd <2023MathematicsSD.docx> --catalog <TITAN catalog json from the CC1 gate> --bank <parse bank dir> --reports <report dir with manifest.tsv>
python -I -B -m unittest discover -s titan_ki/tests -t .
```

The catalog must come from `project("TITAN").catalog()` run on `main` (the CC1 gate refuses
other branches). Sources are kept outside the repository; only hashes enter `data/MANIFEST.json`.

## Known limits (measured, see docs/eval/TITAN_EXAM_INTELLIGENCE_REPORT.md)

- Topic and area labels come from the TITAN classifier; objects, tasks, cognitive features,
  dependency edges and figure roles are `titan-rules-v3` heuristics, not human labels.
- Independent test (seed 5202, Claude-adjudicated): dependency edges precision 0.53 / recall 0.47,
  part objects 0.81 / 0.78, cognitive features precision 1.0 / recall 0.29–0.67.
- 12 of 487 authorised documents have no parse; garbled OCR text is flagged (`text_usable`) and
  excluded by default, but about 1 in 10 sampled unreadable parts still passes the filter.
- Difficulty evidence is population-level (no sample sizes, no discrimination); NHT reports
  publish no statistics. Facility uses the published distribution when complete; the official
  average is kept beside it with a rounding check.
