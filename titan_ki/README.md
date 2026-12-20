# titan-ki — TITAN Exam Knowledge Service (v1, read-only)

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
or `$TITAN_KI_DATA`. Pin a commit and use `git archive <sha> titan_ki` exactly as
Olympus pins NEXUS.

## Capabilities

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
  dependency edges and figure roles are `titan-rules-v1/v2` heuristics, not human labels.
- Dependency edges are a high-precision lower bound (sample recall about 0.3).
- 12 of 487 authorised documents have no parse; 4% of questions are flagged as garbled OCR text
  and are excluded from family/structure queries by default.
- Difficulty evidence is population-level (no sample sizes, no discrimination); NHT reports
  publish no statistics.
