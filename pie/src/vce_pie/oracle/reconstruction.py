"""Independent native-PDF comparison over frozen ORACLE II Dev cohorts."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from .corpus import DevCorpus, SPLIT_SHA
from .pilot import original_path
from .study import ACTION, FORMULA, VIS_REFERENCE, text_of

WORD = re.compile(r"[a-z]{3,}", re.I)
NUMBER = re.compile(r"(?<![a-zA-Z0-9])\d+(?:\.\d+)?(?![a-zA-Z0-9])")
MARK = re.compile(r"(?<!\d)(\d{1,2})\s+marks?\b", re.I)
PART = re.compile(r"(?m)^\s*([a-h])\s*[.)]\s*")
OPTION = re.compile(r"(?m)^\s*([A-E])\s*[.)]\s*")
LATER = re.compile(r"\b(?:hence(?:,? or otherwise)?|using (?:your|the) (?:answer|result)|in part [a-h])\b", re.I)


def digest(value):
    return sha256(value.encode()).hexdigest()


def ordered(rows, salt):
    return sorted(rows,key=lambda row:digest(salt+":"+row[0].sha+":"+row[1]["source_id"]))


def mode(paper,q):
    if paper.exam=="1":
        return "Exam 1"
    section=str(q.get("section") or "")
    # A missing section label stays unknown. Response type is tracked separately.
    if section.lower() in {"section a","section 1"}:
        return "Exam 2 / A"
    if section.lower() in {"section b","section 2"}:
        return "Exam 2 / B"
    if not section and q.get("question_type")=="multiple choice" and q.get("marks")==1:
        return "Exam 2 / A"
    return "Exam 2 / section unresolved"


def manifest_rows(path):
    raw=path.read_bytes()
    if sha256(raw).hexdigest()!=SPLIT_SHA:
        raise ValueError("Expected Split v4 byte identity")
    return {p["sha"]:p for p in json.loads(raw)["papers"] if p["set"]=="dev"}


def samples(corpus):
    current=defaultdict(list)
    visual=[]
    unknown=[]
    for paper in corpus.allowed.values():
        bank=corpus.open_paper(paper)
        ids=Counter(q["source_id"] for q in bank["questions"])
        anchors=Counter((q.get("section"),q.get("question_number")) for q in bank["questions"])
        assets={a["id"]:a for a in bank["assets"]}
        for q in bank["questions"]:
            if ids[q["source_id"]]!=1:
                continue
            row=paper,q,bank["paper"].get("info",{}).get("sitting")
            fields=[text_of(q),*(text_of(p) for p in q.get("sub_parts") or [])]
            if paper.year>=2023:
                current[mode(paper,q)].append(row)
            ref=any(VIS_REFERENCE.search(s) for s in fields)
            if q.get("figures") or ref:
                visual.append(row)
            if (fields[0].strip() and not (q.get("sub_parts") or ACTION.search(fields[0]))
                    and type(q.get("marks")) is int and q["marks"]>0
                    and anchors[(q.get("section"),q.get("question_number"))]==1
                    and not (q.get("marks_mismatch") or q.get("crop_flags"))
                    and corpus.linked_asset(paper,assets,q.get("snapshot_asset"),q["source_id"])):
                unknown.append(row)
    limits={"Exam 1":42,"Exam 2 / A":84,"Exam 2 / B":24}
    audited=[]
    for key,n in limits.items():
        # Preserve main/NHT representation proportionally; the residual is stable.
        group=current[key]
        split=defaultdict(list)
        for row in group:
            split[str(row[2])].append(row)
        quotas={s:n*len(rows)//len(group) for s,rows in split.items()}
        for s in sorted(split,key=lambda s:(-(n*len(split[s])%len(group)),s))[:n-sum(quotas.values())]:
            quotas[s]+=1
        for s,rows in sorted(split.items()):
            audited+=ordered(rows,"reconstruction-v1")[:quotas[s]]
    if len(audited)!=150:
        raise ValueError("Frozen current-study cohort has an unresolved classification")
    # Visual review prioritises current and preserves historical controls.
    visual_sample=ordered([r for r in visual if r[0].year>=2023],"visual-v1")[:60]
    visual_sample+=ordered([r for r in visual if r[0].year<2023],"visual-v1")[:40]
    if len(visual_sample)!=100:
        raise ValueError("Visual study stratum is incomplete")
    return current,audited,visual_sample,unknown


def question_pages(document,question):
    import pymupdf as fitz

    entries=[]
    for region in (question.get("crop") or {}).get("regions") or []:
        n=region.get("page")
        lo,hi=region.get("topRatio"),region.get("cutBottom")
        if (type(n) is not int or not 1<=n<=len(document) or not isinstance(lo,(int,float))
                or not isinstance(hi,(int,float)) or not 0<=lo<hi<=1.001):
            continue
        page=document[n-1]
        r=page.rect
        box=fitz.Rect(0,r.height*lo,r.width,min(r.height,r.height*hi))
        entries.append((n,page,box))
    return entries


def coverage(extracted,native,pattern):
    a,b=Counter(pattern.findall(extracted.lower())),Counter(pattern.findall(native.lower()))
    return None if not a else sum((a&b).values())/sum(a.values())


def native_figure_support(entries,questions):
    import pymupdf as fitz

    regions=questions.get("figures") or []
    matched=0
    for f in regions:
        box=f.get("box_2d")
        if not isinstance(box,list) or len(box)!=4:
            continue
        for number,page,window in entries:
            if number!=f.get("page"):
                continue
            y,x,yy,xx=box
            r=page.rect
            frame=fitz.Rect(x*r.width/1000,y*r.height/1000,xx*r.width/1000,yy*r.height/1000)
            if not frame.get_area() or (frame&window).get_area()<0.70*frame.get_area():
                continue
            strokes=sum(bool(d["rect"].intersects(frame)) for d in page.get_drawings())
            images=sum(bool(fitz.Rect(img["bbox"]).intersects(frame)) for img in page.get_image_info())
            if strokes>=3 or images:
                matched+=1
                break
    return len(regions),matched


def information_frame(native, mode_name, q, figure_tags):
    """Classify the answer representation before looking for any action cue."""
    options=set(OPTION.findall(native))
    choice=mode_name=="Exam 2 / A" and len(options)>=4
    parts=q.get("sub_parts") or []
    native_parts=set(PART.findall(native))
    text=native.lower()
    if choice:
        contract="select among visible alternatives"
    elif mode_name!="Exam 2 / A" and native_parts and parts:
        contract="produce separately marked results"
    elif mode_name!="Exam 2 / A" and native.strip():
        contract="provide a written mathematical response"
    else:
        contract="unresolved response contract"

    display=tuple(name for name,present in (
        ("segmented written response",len(native_parts)>=2),
        ("choice representations",choice),
        ("numeric or symbolic givens",bool(NUMBER.search(native))),
        ("explicit prior-result wording",bool(LATER.search(native))),
        ("visual reference",bool(VIS_REFERENCE.search(native))),
        ("tagged visual region",figure_tags>0),
    ) if present)
    if not choice:
        return contract,display,"requires semantic or human analysis"
    # The candidate answer object is inferred from the actual option strings, not a verb list.
    lines=re.split(r"(?m)^\s*[A-E]\s*[.)]\s*",native,maxsplit=5)[1:]
    if len(lines)>=4 and all(re.match(r"\s*[-−+\d(\[\{]",x) for x in lines[:4]):
        precision="choose a numeric, interval, or set candidate"
    elif sum("=" in x[:50] for x in lines[:4])>=3:
        precision="choose a relation or formula"
    elif figure_tags>=4:
        precision="choose among visual candidates (provisional)"
    else:
        precision="mathematical choice target unresolved"
    return contract,display,precision


def observe(document,row):
    paper,q,_=row
    entries=question_pages(document,q)
    native="\n".join(page.get_text("text",clip=box,sort=True) for _,page,box in entries)
    sections=(q,*tuple(q.get("sub_parts") or ()))
    method_text="\n".join(text_of(p) for p in sections)
    coverage_words=coverage(method_text,native,WORD)
    coverage_numbers=coverage(method_text,native,NUMBER)
    qnum=str(q.get("question_number"))
    anchor=bool(re.search(rf"\bquestion\s+{re.escape(qnum)}\b",native,re.I)) if qnum.isdigit() else False
    marks=q.get("marks")
    native_marks=[int(x) for x in MARK.findall(native)]
    part_count=len(q.get("sub_parts") or [])
    local_mark_agreement=type(marks)==int and bool(marks in native_marks or (part_count and sum(native_marks)==marks))
    official_choice=paper.exam=="2" and mode(paper,q)=="Exam 2 / A" and len(set(OPTION.findall(native)))>=4
    figures,matched=native_figure_support(entries,q)
    contract,info,target=information_frame(native,mode(paper,q),q,figures)
    uncertainty=[]
    if not anchor:
        uncertainty.append("question anchor unavailable or outside the proposed crop window")
    if coverage_words is None or coverage_words<.8:
        uncertainty.append("weak source overlap for extracted words")
    if coverage_numbers is not None and coverage_numbers<.8:
        uncertainty.append("weak source overlap for extracted numeric atoms")
    if figures!=matched:
        uncertainty.append("figure linkage lacks sufficient native graphic support")
    has_figure_reference=bool(VIS_REFERENCE.search(native))
    return {
        "page_regions":len(entries),"anchor":anchor,
        "word_80":coverage_words is not None and coverage_words>=.8,
        "number_80":coverage_numbers is not None and coverage_numbers>=.8,
        "number_evaluable":coverage_numbers is not None,
        "marks_explicit_or_sum":local_mark_agreement,"marks_policy_only":bool(official_choice and marks==1),
        "native_part_labels":len(set(PART.findall(native))),"titan_parts":part_count,
        "choice_blocks":len(set(OPTION.findall(native)))>=4,
        "missing_titan_section":paper.exam=="2" and not q.get("section"),
        "figure_regions":figures,"supported_figure_regions":matched,
        "visual_reference":has_figure_reference,"formula_spans":len(FORMULA.findall(method_text)),
        "response_contract":contract,"observable_features":info,"answer_object":target,
        "strict_whole_question_fidelity":"UNADJUDICATED",
        "mathematical_solution":"NOT RUN",
        "uncertainty":uncertainty,
    }


def describe(rows):
    observations=[item["observations"] for item in rows]
    return {
        "questions":len(rows),
        "with_native_window":sum(p["page_regions"]>0 for p in observations),
        "own_native_question_anchor":sum(p["anchor"] for p in observations),
        "word_coverage_at_least_80pct":sum(p["word_80"] for p in observations),
        "numeric_coverage_at_least_80pct":sum(p["number_80"] for p in observations),
        "numeric_coverage_evaluable":sum(p["number_evaluable"] for p in observations),
        "marks_native_explicit_or_sum":sum(p["marks_explicit_or_sum"] for p in observations),
        "marks_supported_by_mcq_policy":sum(p["marks_policy_only"] for p in observations),
        "with_native_part_labels":sum(p["native_part_labels"]>0 for p in observations),
        "missing_titan_section":sum(p["missing_titan_section"] for p in observations),
        "missing_section_with_native_choice_block":sum(p["missing_titan_section"] and p["choice_blocks"] for p in observations),
        "questions_with_linked_figure_regions":sum(p["figure_regions"]>0 for p in observations),
        "native_supported_figure_regions":sum(p["supported_figure_regions"] for p in observations),
        "linked_figure_regions":sum(p["figure_regions"] for p in observations),
        "native_visual_reference":sum(p["visual_reference"] for p in observations),
        "answer_contracts":dict(Counter(p["response_contract"] for p in observations)),
        "answer_objects":dict(Counter(p["answer_object"] for p in observations)),
        "observable_features":dict(Counter(f for p in observations for f in p["observable_features"])),
        "uncertainty":dict(Counter(f for p in observations for f in p["uncertainty"])),
        "strict_whole_question_adjudications":0,
    }


def run(corpus,split,originals,ledger):
    import pymupdf as fitz

    authenticated=manifest_rows(split)
    current,sample,visual,unknown=samples(corpus)
    tasks=defaultdict(dict)
    for name,items in (("audit",sample),("visual",visual),("unknown",unknown)):
        for paper,q,sitting in rows_unique(items):
            tasks[paper][q["source_id"]]=(paper,q,sitting)
    observed={}
    for paper,entries in tasks.items():
        path=original_path(originals,authenticated[paper.sha])
        with fitz.open(path) as doc:
            for row in entries.values():
                paper,q,sitting=row
                ob=observe(doc,row)
                observed[(paper.sha,q["source_id"])]={
                    "source_sha":paper.sha,"question_anchor":q["source_id"],
                    "sitting":sitting,"mode":mode(paper,q),"year":paper.year,"observations":ob,
                }
    def records(items):
        return [observed[(p.sha,q["source_id"])] for p,q,_ in rows_unique(items)]

    audits=records(sample)
    visual_rows=records(visual)
    missing=records(unknown)
    if ledger:
        if any((p/".git").exists() for p in ledger.resolve().parents):
            raise ValueError("Private source checkpoint must stay outside Git")
        ledger.parent.mkdir(parents=True,exist_ok=True)
        temp=ledger.with_suffix(".tmp")
        temp.write_text(json.dumps({"audit":audits,"visual":visual_rows,"unknown":missing},ensure_ascii=False),encoding="utf-8")
        temp.replace(ledger)
    real_profile={}
    for label,rows in current.items():
        marks=Counter(q.get("marks") for p,q,s in rows)
        real_profile[label]={
            "questions":len(rows),"sittings":dict(Counter(str(s or "unknown") for p,q,s in rows)),
            "titan_marks":{str(k):v for k,v in marks.items()},
            "titan_tagged_visual":sum(bool(q.get("figures")) for p,q,s in rows),
            "titan_multipart":sum(bool(q.get("sub_parts")) for p,q,s in rows),
            "native_comparison":describe([r for r in audits if r["mode"]==label]),
        }
    return {
        "protocol":"oracle-ii-source-and-exposure-v1",
        "current_exams_profile":real_profile,"source_comparison":describe(audits),
        "visual_candidate_source_comparison":describe(visual_rows),
        "previous_unknown_population_comparison":describe(missing),
        "unique_compared_records":len(observed),
    }


def rows_unique(rows):
    seen=set()
    for p,q,s in rows:
        anchor=(p.sha,q["source_id"])
        if anchor not in seen:
            seen.add(anchor)
            yield p,q,s


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("bank",type=Path)
    p.add_argument("originals",type=Path)
    p.add_argument("--private-ledger",type=Path)
    args=p.parse_args()
    print(json.dumps(run(DevCorpus(args.manifest,args.bank),args.manifest,args.originals,args.private_ledger),
                     ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
