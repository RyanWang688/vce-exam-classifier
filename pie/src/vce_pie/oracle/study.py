"""Evidence-based shape discovery from authorised question records."""

from collections import Counter
from dataclasses import asdict, dataclass
from functools import lru_cache
from itertools import pairwise
import json
from pathlib import Path
import re

FORMULA = re.compile(r"\\\((.*?)\\\)|\\\[(.*?)\\\]", re.S)
DIRECTION = re.compile(r"^(?:\s|\([a-zivx]+\)|[a-z]\.)*([A-Za-z][A-Za-z'-]+)\b")
ACTION = re.compile(
    r"\b(find|determine|calculate|show|state|sketch|draw|give|explain|write|evaluate|solve|verify|"
    r"describe|specify|express|prove|complete|estimate|identify|use|differentiate|define)\b", re.I,
)
LINK = re.compile(r"\bpart(?:s)?\s+(?:\(([a-z]+)\)|([a-z]+(?:\.[ivx]+)?)(?=[.\s,;]|$))", re.I)
GUIDANCE = re.compile(r"\b(hence|using|deduce|show that|verify|justify|explain)\b", re.I)
VIS_REFERENCE = re.compile(r"\b(in|on|from|below|shown|above|opposite)\s+(?:the\s+)?"
                           r"(graph|diagram|figure|table|plot)\b|"
                           r"\b(graph|diagram|figure|table|plot)\b\s+(?:below|above|shown|opposite)\b", re.I)
UNITS = re.compile(r"\d\s*(hours?|minutes?|seconds?|kilograms?|metres?|centimetres?|"
                   r"kilometres?|litres?|hectares?|dollars?|kg|km|cm|mm)\b", re.I)


@dataclass(frozen=True)
class ExaminationQuestionDNA:
    paper: str
    question: str
    year: int
    exam: str
    sitting: str
    course_cohort: str
    provenance_policy: str
    response_form: str
    observed_archetype: tuple[str, ...]
    mathematical_mechanism: tuple[str, ...]
    context_evidence: tuple[str, ...]
    visual_regions: int
    linked_visual_regions: int
    visual_reference: bool
    information_arrangement: tuple[str, ...]
    hidden_relationships: str
    cognitive_signals: tuple[str, ...]
    strategy_evidence: tuple[str, ...]
    critical_insight: str
    subquestion_dependencies: tuple[tuple[str, str], ...]
    unresolved_references: int
    marks: int | None
    part_marks: tuple[int | None, ...]
    curriculum_primary: str
    curriculum_supporting: tuple[str, ...]
    exam_policy: str
    uncertainty: tuple[str, ...]
    formulas: int
    parsed_formulas: int
    structure_candidate: bool
    math_candidate: bool
    visual_assets_complete: bool
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True)
class ExaminationBlueprintDNA:
    year: int
    exam: str
    cohort: str
    sitting: str
    questions: int
    marks: int
    figure_questions: int
    multi_part: int
    response_forms: dict[str,int]
    provisional_admitted_topic_marks: dict[str,int]
    ordered_sections: tuple[tuple[int,int,int], ...]

def policy(paper):
    if 2023 <= paper.year <= 2027 and paper.exam in {"1","2"}:
        return "technology-free" if paper.exam=="1" else "approved-technology"
    return "historical-policy-unverified"


def cohort(year):
    return "2023–2027 verified design" if 2023<=year<=2027 else "historical; exact design unverified"


def text_of(record):
    text=record.get("text")
    return text if isinstance(text,str) else ""


def positive_int(value):
    return type(value) is int and value>0


@lru_cache(maxsize=12_000)
def mie_observation(formula):
    from mie.math_semantic.parser import parse_to_canonical_ir

    ir=parse_to_canonical_ir(formula,provenance="oracle:dev:titan-base74")
    kind=getattr(ir,"kind",None)
    return bool(ir.parse_ok), str(kind) if kind is not None else "unknown", bool(ir.constraints)


def formula_observations(texts):
    count=parsed=constrained=0
    kinds=set()
    for text in texts:
        for groups in FORMULA.findall(text):
            expression=next((g.strip() for g in groups if g.strip()),"")
            if not expression:
                count+=1
                continue
            count+=1
            ok,kind,has_constraint=mie_observation(expression)
            if ok:
                parsed+=1
                kinds.add(kind)
                constrained+=has_constraint
    return count,parsed,constrained,tuple(sorted(kinds))


def observe(corpus,paper,bank,q,duplicate=False):
    assets={a["id"]:a for a in bank["assets"]}
    parts=tuple(q.get("sub_parts") or ())
    stem=text_of(q)
    fields=(stem,*(text_of(s) for s in parts))
    marks=q.get("marks")
    parts_marks=tuple(p.get("marks") for p in parts)
    part_labels=[re.sub(r"[^a-z0-9]","",str(p.get("label") or "").lower()) for p in parts]
    figure_rows=q.get("figures") or ()
    figures=tuple(
        f["image_asset"] for f in figure_rows if f.get("status")=="ok"
        and len(f.get("box_2d") or ())==4
        and corpus.linked_asset(paper,assets,f.get("image_asset"),q["source_id"])
    )
    snapshot=q.get("snapshot_asset")
    snapshot_ok=bool(corpus.linked_asset(paper,assets,snapshot,q["source_id"]))
    blocks=[]
    if duplicate:
        blocks.append("duplicated question anchor")
    if not any(t.strip() for t in fields):
        blocks.append("missing readable content")
    if not positive_int(marks):
        blocks.append("missing positive main marks")
    if parts and (any(not positive_int(m) for m in parts_marks)
                  or sum(m for m in parts_marks if positive_int(m))!=marks
                  or len(set(part_labels))!=len(part_labels) or not all(part_labels)):
        blocks.append("unreconciled part marks or labels")
    if q.get("marks_mismatch"):
        blocks.append("upstream mark conflict")
    if q.get("crop_flags"):
        blocks.append("upstream crop issue")
    if not snapshot_ok:
        blocks.append("unresolved question snapshot")
    count,parsed,constraints,kinds=formula_observations(fields)
    math_warnings=[]
    if q.get("math_problems") or any("�" in t for t in fields):
        math_warnings.append("upstream or visible notation issue")
    if any(t.count("\\(")!=t.count("\\)") or t.count("\\[")!=t.count("\\]") for t in fields):
        math_warnings.append("unbalanced formula delimiters")
    if parsed != count:
        math_warnings.append("at least one displayed expression abstained")
    if not count:
        math_warnings.append("no delimited formula to check")
    refs=[]
    unresolved=0
    for i,(label,part) in enumerate(zip(part_labels,parts)):
        for a,b in LINK.findall(text_of(part)):
            key=(a or b).lower().replace(".","")
            if sum(p==key for p in part_labels[:i])==1:
                refs.append((label,key))
            else:
                unresolved+=1
    references=tuple(dict.fromkeys(refs))
    visual_reference=any(VIS_REFERENCE.search(t) for t in fields)
    visual_complete=len(figures)==len(figure_rows)
    context=tuple(sorted({m.lower() for t in fields for m in UNITS.findall(t)}))
    actions=tuple(next(iter(ACTION.findall(t)), "unknown").lower() for t in fields if t.strip())
    guidance=tuple(sorted({m.lower() for t in fields for m in GUIDANCE.findall(t)}))
    # Mixed/unknown labels remain visible. Surface operations are not verified solution paths.
    uncertainty=tuple(dict.fromkeys([
        *blocks,*math_warnings,
        *([] if visual_complete else ["unresolved figure"]),
        *(["visual dependence requires original-page judgement"] if figure_rows or visual_reference else []),
        *(["upstream review note"] if q.get("review_reasons") else []),
        "no independent whole-question source-fidelity verdict",
        "teacher calibration absent",
    ]))
    info=bank["paper"].get("info") or {}
    return ExaminationQuestionDNA(
        paper.sha,str(q["source_id"]),paper.year,paper.exam,str(info.get("sitting") or "unknown"),cohort(paper.year),
        "Split v4 Dev; VCAA local research",str(q.get("question_type") or "unknown"),
        actions,kinds,context,len(figure_rows),len(figures),
        visual_reference,tuple(f"part:{label}" for label in part_labels) or ("single",),
        "unassessed",guidance+tuple(["displayed constraint"] if constraints else []),
        tuple(f"explicit reference to ({r})" for _,r in references),"unassessed",references,unresolved,
        marks if positive_int(marks) else None,tuple(m if positive_int(m) else None for m in parts_marks),
        str(q.get("topic") or "unknown"),
        tuple(sorted({str(p["topic"]) for p in parts if p.get("topic") and p["topic"]!=q.get("topic")})),
        policy(paper),uncertainty,count,parsed,not blocks,not blocks and not math_warnings,
        visual_complete,tuple(([snapshot] if snapshot_ok else [])+list(figures)),
    )


def discover(corpus, ledger=None):
    rows=[]
    papers=[]
    leading=Counter()
    missing=0
    for paper in corpus.allowed.values():
        try:
            bank=corpus.open_paper(paper)
        except FileNotFoundError:
            missing+=1
            continue
        ids=Counter(q["source_id"] for q in bank["questions"])
        anchors=Counter((q.get("section"),q.get("question_number")) for q in bank["questions"])
        observed=[observe(corpus,paper,bank,q,ids[q["source_id"]]>1
                          or anchors[(q.get("section"),q.get("question_number"))]>1) for q in bank["questions"]]
        for q in bank["questions"]:
            leading.update(m[1].lower() for item in [q,*(q.get("sub_parts") or [])]
                           if (m:=DIRECTION.match(text_of(item))))
        rows.extend(observed)
        info=bank["paper"].get("info") or {}
        slices=[]
        for i in range(3):
            group=observed[i*len(observed)//3:(i+1)*len(observed)//3]
            slices.append((len(group),sum(q.marks or 0 for q in group),
                           sum(q.visual_regions>0 for q in group)))
        papers.append(asdict(ExaminationBlueprintDNA(
            paper.year,paper.exam,cohort(paper.year),str(info.get("sitting") or "unknown"),
            len(observed),sum(row.marks or 0 for row in observed),
            sum(row.visual_regions>0 for row in observed),
            sum(row.information_arrangement!=("single",) for row in observed),
            dict(Counter(row.response_form for row in observed)),
            dict(sum_topic_marks([row for row in observed if row.structure_candidate])),
            tuple(slices),
        )))
    if ledger is not None:
        dump_ledger(ledger,rows)
    return {
        "source": {
            "dev_exams":len(corpus.allowed),
            "official_dev_sample_booklets_excluded":sum(p.role=="official-sample" for p in corpus.entries),
            "old_dev_reports_metadata_only":sum(p.role=="non_exam:report" for p in corpus.entries),
            "opened_papers":len(papers),"missing":missing,"titan":corpus.parser,
            "licensed_scope":"VCAA published Mathematical Methods; local research over the frozen Dev set",
        },
        "funnel": summary(rows),
        "by_design_and_exam": {
            f"{scope} / Exam {exam}": summary(group) | {
                "paper_count":sum(p["cohort"]==scope and p["exam"]==exam for p in papers),
            }
            for scope,exam in sorted({(r.course_cohort,r.exam) for r in rows})
            if (group:=[r for r in rows if (r.course_cohort,r.exam)==(scope,exam)])
        },
        "by_sitting": dict(Counter(r.sitting for r in rows)),
        "leading_tokens_unforced": dict(leading.most_common(24)),
        "paper_blueprints": papers,
    },rows


def summary(rows):
    good=[r for r in rows if r.structure_candidate]
    visual=[r for r in rows if r.visual_regions]
    pair_counts=Counter((r.curriculum_primary,t) for r in good for t in r.curriculum_supporting)
    sequences=Counter(" → ".join((r.observed_archetype if r.information_arrangement==("single",)
                                  else r.observed_archetype[-len(r.information_arrangement):])[:6]) for r in good)
    transitions=Counter(f"{a} → {b}" for r in good if r.information_arrangement!=("single",)
                        for a,b in pairwise(r.observed_archetype[-len(r.information_arrangement):]))
    return {
        "questions":len(rows),"structure_candidates":len(good),
        "formula_profile_questions":sum(r.formulas>0 for r in rows),
        "formula_spans":sum(r.formulas for r in rows),"mie_parsed_spans":sum(r.parsed_formulas for r in rows),
        "condition_screen_candidates":sum(r.math_candidate for r in rows),
        "source_verified_whole_question":0,
        "figure_tagged_questions":len(visual),
        "visual_asset_complete_given_tag":sum(r.visual_assets_complete for r in visual),
        "visual_regions":sum(r.visual_regions for r in visual),
        "linked_visual_regions":sum(r.linked_visual_regions for r in visual),
        "tagged_with_textual_visual_reference":sum(r.visual_reference for r in visual),
        "visual_reference_without_figure_tag":sum(r.visual_reference for r in rows if not r.visual_regions),
        "both_condition_screen_and_complete_linkage_if_tagged":sum(
            r.math_candidate and r.visual_assets_complete for r in rows
        ),
        "multipart_questions":sum(r.information_arrangement!=("single",) for r in rows),
        "explicit_prior_part_questions":sum(bool(r.subquestion_dependencies) for r in rows),
        "explicit_prior_part_links":sum(len(r.subquestion_dependencies) for r in rows),
        "unresolved_part_references":sum(r.unresolved_references for r in rows),
        "response_form":dict(Counter(r.response_form for r in rows)),
        "guidance_signal_questions":dict(Counter(g for r in rows for g in r.cognitive_signals)),
        "recurrent_structure_shapes_top":dict(Counter(
            " | ".join((r.response_form, "figure" if r.visual_regions else "no-tag",
                        "single" if r.information_arrangement==("single",) else "multipart",
                        ",".join(r.mathematical_mechanism) or "unknown")) for r in good
        ).most_common(12)),
        "units_witness_questions":sum(bool(r.context_evidence) for r in rows),
        "upstream_topic_provisional_counts":dict(Counter(r.curriculum_primary for r in good)),
        "upstream_topic_provisional_marks":dict(sum_topic_marks(good)),
        "joint_topic_ordered_pairs_top":dict((" → ".join(k),v) for k,v in pair_counts.most_common(14)),
        "archetype_signatures":len(sequences),
        "observed_sequences_top":dict(sequences.most_common(14)),
        "multipart_action_transitions_top":dict(transitions.most_common(14)),
        "mie_kinds_top":dict(Counter(k for r in rows for k in r.mathematical_mechanism).most_common(18)),
        "uncertainty_counts":dict(Counter(t for r in rows for t in r.uncertainty)),
    }


def sum_topic_marks(rows):
    values=Counter()
    for r in rows:
        values[r.curriculum_primary]+=r.marks or 0
    return values


def dump_ledger(output: Path,rows):
    # Private, outside every Git checkout, including linked worktrees.
    output=output.resolve()
    if any((p/".git").exists() for p in output.parents):
        raise ValueError("Question-linked ledger must remain outside Git.")
    output.parent.mkdir(parents=True,exist_ok=True)
    temporary=output.with_suffix(output.suffix+".tmp")
    with temporary.open("w",encoding="utf-8",newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(asdict(row),ensure_ascii=False)+"\n")
    temporary.replace(output)
