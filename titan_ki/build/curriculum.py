"""Build the curriculum graph skeleton from the official VCAA Study Design.

Only the unmodified official document is accepted (frozen sha256, the same
digest ATHENA's locator index pins). Node names are short locator labels;
the full official wording is not copied into the repository.

usage: python -I -B titan_ki/build/curriculum.py --sd <2023MathematicsSD.docx>
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import docx_blocks, label_of, sha256_file, write_json  # noqa: E402
import vocab  # noqa: E402

SD_SHA = "ec2c932bf1f302cbc1a8c1da630a685b7520aa0c8e213cc3e99d11b2a0b27f84"
SD_URL = "https://www.vcaa.vic.edu.au/sites/default/files/2025-10/2023MathematicsSD.docx"
VERSION = "vcaa-mathematics-sd-2023-2027"
SUBJECTS = {"Mathematical Methods": "MM", "Specialist Mathematics": "SM", "General Mathematics": "GM"}
EXAM_SCOPE = {
    # From the Study Design 'External assessment' sections (paragraph locators recorded per node).
    "MM": {"exam1": {"technology": "technology-free", "outcomes": ["O1"]},
           "exam2": {"technology": "CAS-assumed", "outcomes": ["O1", "O2", "O3"]}},
    "SM": {"exam1": {"technology": "technology-free", "outcomes": ["O1"]},
           "exam2": {"technology": "CAS-assumed", "outcomes": ["O1", "O2", "O3"]}},
    "GM": {"exam1": {"technology": "CAS-assumed", "outcomes": ["O1", "O2", "O3"]},
           "exam2": {"technology": "CAS-assumed", "outcomes": ["O1", "O2", "O3"]}},
}


def parse(path):
    nodes, edges = {}, []
    subj = unit = aos = aos_name = group = outcome = kind = None
    last_l1 = None
    counters = {}

    def add(node_id, **kw):
        nodes[node_id] = dict(id=node_id, **kw)
        return node_id

    for idx, typ, style, payload in docx_blocks(path):
        if typ != "p" or not payload:
            continue
        text = payload
        if style == "VCAAHeading1":
            m = re.fullmatch(r"(Unit [12]|Units 3 and 4): (.+)", text)
            subj = SUBJECTS.get(m[2]) if m else None
            unit = {"Unit 1": "U1", "Unit 2": "U2", "Units 3 and 4": "U34"}[m[1]] if subj else None
            aos = outcome = kind = group = None
            if subj:
                add(f"VCE.{subj}.{unit}", type="unit", subject=subj, unit=unit, name=text,
                    source={"paragraph": idx})
            continue
        if not subj:
            continue
        if style == "VCAAHeading2":
            m = re.fullmatch(r"Area of Study (\d)", text)
            outcome = kind = group = None
            aos = f"AOS{m[1]}" if m else None
            aos_name = None
            if text in ("Outcomes", "School-based assessment", "External assessment", "Assessment"):
                aos = None
            continue
        if style == "VCAAHeading3":
            m = re.fullmatch(r"Outcome (\d)", text)
            if m:
                outcome, kind, aos = f"O{m[1]}", None, None
                add(f"VCE.{subj}.{unit}.{outcome}", type="outcome", subject=subj, unit=unit,
                    name=f"Outcome {m[1]}", source={"paragraph": idx})
                edges.append([f"VCE.{subj}.{unit}", "contains", f"VCE.{subj}.{unit}.{outcome}"])
                continue
            if aos and aos_name is None:
                aos_name = text
                add(f"VCE.{subj}.{unit}.{aos}", type="area_of_study", subject=subj, unit=unit,
                    name=text, source={"paragraph": idx})
                edges.append([f"VCE.{subj}.{unit}", "contains", f"VCE.{subj}.{unit}.{aos}"])
                continue
            group = text if aos else group
            continue
        if style == "VCAAHeading4" and aos:
            group = text
            continue
        if style == "VCAAHeading5" and outcome:
            kind = {"Key knowledge": "K", "Key skills": "S"}.get(text)
            continue
        is_bullet = style.lower().startswith("vcaabullet")
        if not is_bullet:
            if outcome and kind is None and text.startswith("On completion"):
                nodes[f"VCE.{subj}.{unit}.{outcome}"]["statement_label"] = label_of(text, 16)
            continue
        level = 2 if style.lower().endswith("level2") else 1
        if aos:
            parent = f"VCE.{subj}.{unit}.{aos}"
            key = (parent, "C")
            counters[key] = counters.get(key, 0) + 1
            nid = f"{parent}.C{counters[key]:02d}"
            add(nid, type="content", subject=subj, unit=unit, area_of_study=f"VCE.{subj}.{unit}.{aos}",
                group=group, level=level, name=label_of(text), source={"paragraph": idx},
                math_objects=vocab.objects(text), operations=vocab.tasks(text))
            if level == 2 and last_l1:
                edges.append([last_l1, "contains", nid])
            else:
                edges.append([parent, "contains", nid])
                last_l1 = nid
        elif outcome and kind:
            parent = f"VCE.{subj}.{unit}.{outcome}"
            key = (parent, kind)
            counters[key] = counters.get(key, 0) + 1
            nid = f"{parent}.{kind}{counters[key]:02d}"
            add(nid, type={"K": "key_knowledge", "S": "key_skill"}[kind], subject=subj, unit=unit,
                outcome=parent, name=label_of(text), source={"paragraph": idx},
                math_objects=vocab.objects(text), operations=vocab.tasks(text),
                technology=("technology-required" if re.search(r"technology", text, re.I)
                            else "by-hand" if re.search(r"by hand", text, re.I) else "unspecified"))
            edges.append([parent, "contains", nid])
    return nodes, edges


def derive(nodes, edges):
    """Rule-derived relations. Each carries method and confidence; none is official."""
    derived = []
    content = [n for n in nodes.values() if n["type"] == "content"]
    for n in content:
        if n["unit"] != "U34":
            continue
        objs = set(n["math_objects"])
        if not objs:
            continue
        pre_subjects = {n["subject"]} | ({"MM"} if n["subject"] == "SM" else set())
        for m in content:
            if m["unit"] in ("U1", "U2") and m["subject"] in pre_subjects and objs & set(m["math_objects"]):
                derived.append({"from": m["id"], "relation": "prerequisite_candidate", "to": n["id"],
                                "shared_objects": sorted(objs & set(m["math_objects"])),
                                "method": vocab.RULES_VERSION, "confidence": "low"})
        # Key knowledge / skills of the same subject that name the same objects.
        for k in nodes.values():
            if k["type"] in ("key_knowledge", "key_skill") and k["unit"] == "U34" and \
                    k["subject"] == n["subject"] and objs & set(k["math_objects"]):
                derived.append({"from": n["id"], "relation": "assessed_through", "to": k["id"],
                                "shared_objects": sorted(objs & set(k["math_objects"])),
                                "method": vocab.RULES_VERSION, "confidence": "low"})
    return derived


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sd", required=True, help="local unmodified official Study Design docx")
    a = ap.parse_args()
    digest = sha256_file(a.sd)
    if digest != SD_SHA:
        raise SystemExit(f"Study Design revision differs from frozen digest: {digest}")
    nodes, edges = parse(a.sd)
    derived = derive(nodes, edges)
    for n in nodes.values():
        n.setdefault("source", {})
        n["source"].update({"document": "VCE Mathematics Study Design 2023-2027", "sha256": SD_SHA})
        n["curriculum_version"] = VERSION
        n["evidence"] = "official-structure"
        n["confidence"] = "high" if n["type"] != "content" or n["name"] else "medium"
    graph = {
        "schema": "titan-ki/curriculum-graph/v1",
        "curriculum_version": VERSION,
        "source": {"url": SD_URL, "sha256": SD_SHA, "locator": "zero-based child index of word/document.xml body"},
        "exam_scope": EXAM_SCOPE,
        "coverage": {
            "included": ["MM U1-U4", "SM U1-U4", "GM U1-U4"],
            "missing": [{"scope": "Victorian Curriculum Mathematics Years 7-10", "reason": "official source not yet obtained (P2)"},
                        {"scope": "Foundation Mathematics", "reason": "out of P0/P1 scope"}],
        },
        "nodes": dict(sorted(nodes.items())),
        "edges": edges,
        "derived_edges": derived,
        "notes": [
            "Node names are short locator labels; the official wording is in the source document at source.paragraph.",
            "type=content are the 'This area of study includes' dot points; key_knowledge/key_skill belong to outcomes.",
            "derived_edges are rule heuristics (shared mathematical objects), never official prerequisites.",
            "Historical exam frequency is attached separately (historical_profile) and is never a measure of importance.",
        ],
    }
    print(write_json("curriculum_graph.json", graph))
    by = {}
    for n in nodes.values():
        by[(n["subject"], n["unit"], n["type"])] = by.get((n["subject"], n["unit"], n["type"]), 0) + 1
    for k in sorted(by):
        print(*k, by[k])
    print("derived", len(derived))


if __name__ == "__main__":
    main()
