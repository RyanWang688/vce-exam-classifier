"""Command-line entry point for the Prometheus research slice."""

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
from random import Random
import sys

from .cohorts import advanced_requests, c1_metrics, demand_signature, ladder_requests
from .construction import construct
from .curriculum import audit_legacy, crosswalk
from .model import OutsideScope, Request
from .nexus import VERSION, solve_request
from .publication import build
from .teaching import diagnose, execute_errors
from .verification import review


def _show(item, outcome):
    print("```text\n"+item.text+"\n```\n")
    print(f"**数学状态** · {outcome.mathematics}。语义 {outcome.semantics}。\n")
    for i, step in enumerate(outcome.solution.steps):
        previous = ", ".join(chr(97+k) for k in step.parents) or "题面条件"
        print(f"- **({chr(97+i)}) {step.operation}** · 依赖 {previous}。{step.argument} "
              f"结果 `{step.value}`。证据 · {step.certificate}")
    print()


def catalogue():
    mapping=crosswalk()
    last=None
    for title,band,spec in ladder_requests():
        if title!=last:
            print(f"## {title}\n")
            last=title
        item=construct(spec)
        outcome=review(item,item.text)
        print(f"### 设计档 {band} · `{item.digest[:12]}`\n")
        skills = dict.fromkeys(f"{mapping[op][0]} ({mapping[op][1]})"
                               for op in outcome.solution.problem.graph.operations)
        print("**教学技能及来源定位** · " + ", ".join(skills) + "。\n")
        _show(item,outcome)


def blind():
    cases=[construct(request) for _,_,request in ladder_requests()]
    seen={q.digest for q in cases}
    extended=[]
    for _,request in advanced_requests():
        q=construct(request)
        if q.digest not in seen:
            extended.append(q)
            if len(extended)==6:
                break
    samples=[q.text for q in cases+extended]
    trial=construct(Request(("conditional",),1717))
    rows=trial.text.splitlines()
    t=trial.problem.model.trial
    rows[0]=(f"A batch contains {t.count} independent tests, each passing with probability {t.chance}. "
             "Let X be the number of passes.")
    samples.append("\n".join(rows))
    Random(20261207).shuffle(samples)
    print("# Prometheus · Round-one teacher review\n")
    print("Read each student-facing excerpt independently. Record the inferred principal and supporting skills, "
          "clarity of conditions, time and a difficulty score from 1 to 10. Flag serious issues and abstentions.\n")
    for i, sample in enumerate(samples,1):
        print(f"## Item {i:02}\n\n```text\n{sample}\n```\n")


def metrics(fixture):
    counts=c1_metrics(fixture)
    diagnoses={}
    advanced={}
    ladders={}
    for title,band,spec in ladder_requests():
        item=construct(spec)
        result=review(item,item.text)
        ladders.setdefault(title,[]).append({
            "intended_band":band,"state":result.mathematics,"depth":result.solution.problem.graph.depth,
            "distinct_decisions":demand_signature(result.solution),"sha256":item.digest,
        })
        if band==10:
            for path in execute_errors(result.solution):
                if path.rule in diagnoses:
                    continue
                candidates,practice=diagnose(result.solution,{path.operation:path.proposed},818)
                diagnoses[path.rule]={
                    "task":path.operation,"error_step":path.mistake,"wrong_result":str(path.proposed),
                    "correction":path.correction,"possible_explanations":[p.rule for p in candidates],
                    "practice_review":review(practice,practice.text).mathematics,
                }
    for title,spec in advanced_requests():
        item=construct(spec)
        result=review(item,item.text)
        advanced.setdefault(title,Counter())[result.mathematics]+=1
    mapping=crosswalk()
    _,exam_checks=build(20261207)
    counts.update(ladders=ladders, advanced=advanced, curriculum={
        "official_positions":284,"legacy_micro_skills":67,"legacy_relationships":133,
        "operational_mappings":len(mapping),"distinct_skill_labels":len({d[0] for d in mapping.values()}),
        "legacy_semantic_discrepancies":audit_legacy(),
    }, wrong_paths=diagnoses, examination=exam_checks)
    return counts


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    generator=sub.add_parser("generate")
    generator.add_argument("request",type=Path,help="JSON request with goals, seed, min_steps and alternatives")
    solver=sub.add_parser("solve")
    solver.add_argument("student_document",type=Path)
    score=sub.add_parser("metrics")
    score.add_argument("fixture",type=Path)
    sub.add_parser("catalogue")
    sub.add_parser("blind")
    args=parser.parse_args()
    try:
        if args.command=="generate":
            data=json.loads(args.request.read_text(encoding="utf-8"))
            data["goals"]=tuple(data["goals"])
            item=construct(Request(**data))
            outcome=review(item,item.text)
            if outcome.solution is None:
                raise OutsideScope(outcome.reason)
            _show(item,outcome)
        elif args.command=="solve":
            print(json.dumps(solve_request({
                "version":VERSION,"student_text":args.student_document.read_text(encoding="utf-8"),
            }),indent=2))
        elif args.command=="metrics":
            print(json.dumps(metrics(args.fixture),indent=2))
        elif args.command=="blind":
            blind()
        else:
            catalogue()
    except (OutsideScope,ValueError,KeyError,TypeError,ImportError) as exc:
        print(f"BLOCKED: {exc}",file=sys.stderr)
        return 2
    return 0


if __name__=="__main__":
    raise SystemExit(main())
