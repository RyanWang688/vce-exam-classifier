"""Local lexical similarity screening for the two evidence-driven research pilots."""

from collections import Counter
import re

from ..prometheus.nexus import VERSION, solve_request
from .visual import FLOW, SCENE, SHIFT, certify_flow, displayed_table, graph_svg, solve_shift


def shingles(text, size):
    # Strip numeric substitutions and layout; compare contiguous normalised word shingles.
    tokens=re.findall(r"[a-z]+|\d+(?:\.\d+)?",text.lower())
    words=tuple("number" if word[0].isdigit() else word for word in tokens)
    return set(zip(*(words[i:] for i in range(size))))


def score(a,b):
    return len(a&b)/len(a|b) if a or b else 0


def screen(corpus):
    pilots={name:shingles(case.prompt,3) for name,case in (("flow",FLOW),("table",SHIFT))}
    screened=0
    nearest=Counter()
    collisions=Counter()
    for p in corpus.allowed.values():
        bank=corpus.open_paper(p)
        for question in bank["questions"]:
            texts=(question.get("text") or "",*(part.get("text") or "" for part in question.get("sub_parts") or []))
            source=shingles("\n".join(texts),3)
            screened+=1
            for name,target in pilots.items():
                nearest[name]=max(nearest[name],score(source,target))
                collisions[name]+=source==target
    return {
        "token_protocol":"three-word shingle Jaccard; numeric tokens replaced",
        "dev_sample_questions":screened,
        "novel_prompt_max_similarity":dict(nearest),
        "normalised_exact_matches":dict(collisions),
        "teacher_authenticity":"BLOCKED",
        "visual_and_solution_path_near_duplicates":"NOT RUN",
        "legacy_text_only_on_new_inputs":{
            name:solve_request({"version":VERSION,"student_text":case.prompt})["state"]
            for name,case in (("flow",FLOW),("table",SHIFT))
        },
        "new_local_readback":{
            "flow":certify_flow(SCENE,graph_svg(SCENE),FLOW.initial),
            "table":solve_shift(displayed_table(),90),
        },
    }
