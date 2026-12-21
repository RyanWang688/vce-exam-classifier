"""Prepare a small private, frozen Dev visual review with source-page identities."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .corpus import DevCorpus, SPLIT_SHA
from .study import VIS_REFERENCE, text_of


def original_path(original_root, entry):
    base = (original_root / entry["base"]).resolve()
    source = (base / entry["rel"]).resolve()
    if not source.is_relative_to(base):
        raise ValueError("Source reference escapes the approved archive.")
    if sha256(source.read_bytes()).hexdigest() != entry["sha"]:
        raise ValueError("Original paper does not match the frozen manifest identity.")
    return source


def select(corpus, manifest_path, original_root):
    # Entries have already been authenticated by DevCorpus.
    raw=manifest_path.read_bytes()
    if sha256(raw).hexdigest()!=SPLIT_SHA:
        raise ValueError("Visual pilot requires the same frozen manifest.")
    manifest=json.loads(raw)
    lookup={r["sha"]:r for r in manifest["papers"] if r["set"]=="dev" and r["sha"] in corpus.allowed}
    grouped={}
    for p in corpus.allowed.values():
        bank=corpus.open_paper(p)
        assets={a["id"]:a for a in bank["assets"]}
        for q in bank["questions"]:
            parts=q.get("sub_parts") or []
            ref=any(VIS_REFERENCE.search(text_of(obj)) for obj in (q,*parts))
            figures=q.get("figures") or []
            if not (figures or ref):
                continue
            snapshot=corpus.linked_asset(p,assets,q.get("snapshot_asset"),q["source_id"])
            if snapshot is None:
                continue
            pages={q.get("page"),*(f.get("page") for f in figures)}
            # Priority strata: current vs historical, Exam 1 vs Exam 2.
            # Select differently tagged and explicitly referenced examples by a frozen hash ordering.
            key=(p.exam,p.year>=2023,"untagged cue" if not figures else "explicit cue" if ref else "implicit")
            identity=f"{p.sha}:{q['source_id']}"
            order=sha256(("oracle-visual-v1:"+identity).encode()).hexdigest()
            grouped.setdefault(key,[]).append((order,p,q,str(snapshot),sorted(n for n in pages if type(n) is int and n>0)))
    output=[]
    for key, choices in sorted(grouped.items()):
        for _,p,q,snapshot,pages in sorted(choices,key=lambda row:row[0])[:1]:
            source=original_path(original_root,lookup[p.sha])
            output.append({
                "pilot_id":f"V{len(output)+1:02}",
                "title_year":p.year,"exam":p.exam,"stratum":list(key),
                "source":str(source),"paper_sha":p.sha,
                "snapshot":snapshot,"question_anchor":q["source_id"],
                "pdf_pages":pages,"question_number":q["question_number"],"section":q["section"],
                "figure_regions":len(q.get("figures") or []),
            })
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",type=Path)
    p.add_argument("bank",type=Path)
    p.add_argument("original_root",type=Path)
    p.add_argument("private_index",type=Path)
    args=p.parse_args()
    output=args.private_index.resolve()
    if any((parent/".git").exists() for parent in output.parents):
        raise ValueError("Question-level pilot index belongs outside Git.")
    output.parent.mkdir(parents=True,exist_ok=True)
    cohort=select(DevCorpus(args.manifest,args.bank),args.manifest,args.original_root)
    output.write_text(json.dumps(cohort,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Selected",len(cohort),"Dev-only pilot questions")


if __name__=="__main__":
    main()
