"""Structure-only TITAN scoring plus per-item local similarity queries."""

from collections import Counter

from engines import ARCH, digest, require, service
from exchange import migrate
from knowledge import PROTOCOL, connect, query
from press import put


def code(f, parts, info):
    tags = {
        "substitution": "33",
        "graphs": "1111",
        "inverse": "113",
        "claim": "222",
        "parameter": "232",
        "geometry": "1233",
        "trigonometry": "1131",
        "probability": "44444",
        "calculus": "33313",
        "functions": "31223",
        "calibration": "11332",
    }
    if f == "calibration":
        item = info["B1"]["program"]
        return "1" + ("1" if item["inverse"] else "3") + "332"
    if f == "motion":
        return "233" if parts[0].marks == 1 else "333"
    if f in tags:
        return tags[f]
    if f == "density" and len(parts) > 1:
        return "3344"
    if f in (
        "distribution",
        "sample",
        "variance",
        "normal",
        "binomial",
        "independent",
        "conditional",
        "density",
    ):
        return "4" * len(parts)
    if f in ("log", "iteration", "vertex"):
        return "2"
    if (
        f in ("average", "integral", "normal line", "slope", "secant")
        or f.startswith("compose-")
        and not f.endswith("evaluate")
    ):
        return "3"
    return "1"


def score(root, edition, report, requests):
    s = connect()
    from titan_ki.validate.blueprint_conformance import compare

    key = {q["id"]: q for q in edition["questions"] + edition["mc"]}
    summary = {}
    similarities = {}
    patterns = {}
    features = []
    for n in (1, 2):
        packet = migrate(edition, report, n)
        items = []
        for q in packet.exam.questions:
            i = q.id
            req = requests[i]
            fam = key[i]["family"]
            mc = bool(q.options)
            areas = code(fam, q.parts, edition["figures"])
            parts = [
                {"label": p.id, "marks": p.marks, "area_of_study": "VCE.MM.U34.AOS" + a}
                for p, a in zip(q.parts, areas[: len(q.parts)], strict=True)
            ]
            edges = [
                [u, v, "reuse"]
                for v, sources in q.dependencies.prerequisites.items()
                for u in sources
            ]
            if fam == "motion":
                edges = [
                    [q.parts[0].id, q.parts[1].id, "reuse"],
                    [q.parts[int(parts[0]["marks"] == 1)].id, q.parts[2].id, "reuse"],
                ]
            group = Counter()
            for p in parts:
                group[p["area_of_study"]] += p["marks"]
            row = {
                "id": i,
                "question_type": req["question_type"],
                "marks": req["marks"],
                "area_of_study": group.most_common(1)[0][0],
                "has_figure": req["has_figure"],
                "context": fam
                in (
                    "claim",
                    "motion",
                    "geometry",
                    "probability",
                    "trigonometry",
                    "calculus",
                    "functions",
                    "calibration",
                    "sample",
                    "conditional",
                    "independent",
                ),
                "multi_step": bool(edges)
                or fam in ("composition", "normal line", "sample")
                or fam.startswith("compose-"),
                "parts": [] if mc else parts,
                "dependency_edges": edges,
            }
            items.append(row)
            text = req["student_text"].split("drawn to scale.")[-1].strip()
            result = query(s, "check_source_similarity", text=text, top=1)
            res = result["result"]
            similarities[i] = {
                k: res.get(k)
                for k in ("verdict", "best_word_jaccard", "best_shingle_jaccard")
            }
            similarities[i]["missing"] = result["missing"]
            features.append(
                {
                    "text": text,
                    "has_plot": req["has_figure"],
                    "is_mc": mc,
                    "marks": req["marks"],
                    "sub_part_count": len(parts),
                }
            )
            op = key[i].get("task", {}).get("op")
            patterns[i] = [
                fam,
                areas[: len(parts)],
                tuple(p.marks for p in q.parts),
                bool(req["has_figure"]),
                op,
                [(u[-1], v[-1]) for u, v, _ in edges],
            ]
        paper = {"subject": "MM", "exam": str(n), "items": items}
        assessment = compare(paper)
        require(assessment["data_version"] == PROTOCOL["data"], "reference version")
        put(root / f"structure-{n}.json", paper)
        summary[str(n)] = assessment
    vectors = service("features", features, ARCH)
    put(root / "features.json", dict(zip(patterns, vectors, strict=True)))
    put(root / "similarity.json", similarities)
    put(root / "patterns.json", patterns)
    put(root / "conformance.json", summary)
    return {
        "titan": PROTOCOL["data"],
        "similarity": Counter(
            x["verdict"] or "insufficient" for x in similarities.values()
        ),
        "papers": {
            n: [
                p["outside_count"],
                p["aos_l1_distance_to_reference_mean"],
                next(
                    r["value"]
                    for r in p["rows"]
                    if r["metric"] == "mark_share_with_figure"
                ),
            ]
            for n, p in summary.items()
        },
        "fingerprint": digest(patterns),
    }
