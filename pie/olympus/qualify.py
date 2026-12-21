"""Pinned Methods qualification. Run in a dedicated interpreter with OLYMPUS_PROFILE=qualification."""

import platform
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from importlib.metadata import version

import pymupdf
from audit import read
from engines import ARCH, HOME, LIVE, LOCK, digest, prepare, require, run, service
from engines import QUAL as Q
from knowledge import connect, knowledge, query
from pipeline import code_id, open_batch, stage
from press import publish, put
from recommend import suggestions


def tei(s, name, **kw):
    e = query(s, name, **kw)
    require(
        e["contract_version"] == Q["knowledge"]
        and e["source"]["commit"] == Q["code"]
        and e["source"]["code_matches_pinned_commit"]
        and e["result"],
        "untrusted TEI",
    )
    return e["result"]


def preflight(root, integrated, studio):
    require(
        LIVE and integrated and ARCH == Q["nexus"] and LOCK["TITAN"] == Q["titan"],
        "qualification isolation",
    )
    runtime = {
        "python": platform.python_version(),
        "pdf": pymupdf.VersionBind,
        "sympy": version("sympy"),
        "pydantic": version("pydantic"),
        "typst": version("typst"),
        "z3": version("z3-solver"),
        "uv_blob": run(["git", "rev-parse", ARCH + ":engine/uv.lock"]).decode().strip(),
    }
    require(all(Q[k] == v for k, v in runtime.items()), str(runtime))
    package = prepare(ARCH)
    identity = service("identity", {})
    require(
        identity["math"] == Q["math"]
        and identity["student"]["contract_version"] == Q["student"]
        and identity["sympy"] == Q["sympy"],
        "service contract",
    )
    negative = service("risk", [])
    put(root / "negative.json", negative)
    require(
        len(negative) == 13 and all(v["status"] == "failed" for v in negative),
        "adversarial controls",
    )
    s = connect()
    curriculum = tei(s, "get_curriculum", subject="MM", unit="U34")
    spec = tei(s, "get_exam_spec", subject="MM")
    require(
        curriculum["nodes"][0]["source_locator"]["sha256"] == Q["study"]
        and spec["source"]["sha256"] == Q["spec"],
        "official drift",
    )
    refs = {}
    for n in "12":
        arg = {"subject": "MM", "exam": n}
        x = spec["exams"][n]
        require(
            (x["total_marks"], x["writing_minutes"], x["reading_minutes"])
            == (40 * int(n), 60 * int(n), 15),
            "timing",
        )
        bp = tei(s, "get_exam_blueprint", **arg)["historical_preferences"]
        design = tei(s, "get_question_design_priors", **arg)
        require(bp["papers"] == 6 and design["task_transitions"], "reference drift")
        observed = defaultdict(list)
        for r in tei(
            s,
            "get_difficulty_evidence",
            **arg,
            source_stratum="vcaa_official",
            curriculum_era="sd2023",
            limit=1000,
        )["items"]:
            if (
                r["link"] == "exact"
                and r["year"] >= 2023
                and r["observed_facility"] is not None
                and r["features"]["question_type"] != "multiple choice"
            ):
                observed[r["paper"]].append((r["observed_facility"], r["max_mark"]))
        means = [
            sum(v * m for v, m in group) / sum(m for _, m in group)
            for group in observed.values()
        ]
        refs[n] = {
            "envelope": bp["envelope"],
            "support": [min(means), max(means)],
            "linked_papers": len(means),
            "design": design["cognitive_task_rates"],
        }
    source = knowledge()
    require(source["ki"]["curriculum"] == Q["curriculum"], "curriculum drift")
    source.update(
        backend=ARCH,
        advice=suggestions(),
        avoid=[],
        arm="C",
        target=sum(refs["1"]["support"]) / 2,
        qualification=digest(Q),
    )
    meta = {
        "lock": Q,
        "package": package,
        "structured_commit": ARCH,
        "code": code_id(),
        "checkout": run(["git", "rev-parse", "HEAD"]).decode().strip(),
        "source": source,
        "shadow": True,
        "studio": True,
        "runtime": runtime,
        "references": refs,
    }
    put(root / "inputs.json", meta)
    put(root / "contracts.json", identity)
    return meta


def author_checks(root, edition, meta):
    from exchange import migrate, structured_tasks

    tasks = structured_tasks(migrate(edition, {"state": "pending"}, 2), edition)
    written = service(
        "written",
        {
            "binding": digest(edition),
            "questions": edition["questions"],
            "figures": edition["figures"],
            "edges": {},
            "graphs": {},
        },
    )
    put(root / "author-written-precheck.json", written)
    require(
        sum(v["marks"] for v in written) == 100
        and not any(v["status"] == "CONFLICT" for v in written),
        "author written conflict",
    )
    proofs = service("structured", tasks)
    put(root / "author-precheck.json", proofs)
    require(
        len(proofs) == 20 and all(p["status"] == "verified" for p in proofs),
        "author choice conflict",
    )


def design_tags(item):
    fam = item["family"]
    mapping = {
        "graphs": ["composite"],
        "distribution": ["binomial"],
        "parameter": ["polynomial", "equation_solving"],
        "motion": ["kinematics", "polynomial"],
        "calibration": ["polynomial", "derivative", "antiderivative_integral"],
        "substitution": ["composite", "derivative", "antiderivative_integral"],
        "inverse": ["inverse_function", "exponential"],
        "geometry": ["optimisation", "polynomial"],
        "trigonometry": ["circular"],
        "calculus": ["piecewise", "antiderivative_integral"],
        "probability": ["conditional_probability"],
        "density": ["antiderivative_integral", "circular"],
    }
    objects = mapping.get(
        fam, ["composite", "polynomial"] if fam.startswith("compose-") else [fam]
    )

    from titan_ki.build import vocab

    texts = [q["prompt"] for q in item.get("parts", [])] or [item["stem"]]
    return objects, [vocab.tasks(t) for t in texts]


def measure(root, edition, requests):
    s = connect()
    allitems = {i["id"]: i for i in edition["questions"] + edition["mc"]}
    claims = defaultdict(list)
    if (root / "written.json").exists():
        for p in read(root, "written"):
            claims[p["id"][:-1]].extend(t["operation"] for t in p["tasks"])
    risks = {}
    plans = {}
    specs = []
    ids = []
    summaries = {}
    for n in "12":
        packet = read(root, "structure-" + n)
        packet.update(
            technology="technology-free" if n == "1" else "CAS",
            writing_minutes=60 * int(n),
            reading_minutes=15,
        )
        for row in packet["items"]:
            uid = row["id"]
            item = allitems[uid]
            objects, tasks = design_tags(item)
            row["tasks"] = sorted({t for group in tasks for t in group})
            row["cognitive"] = {
                "multi_step": row["multi_step"],
                "reasoning": bool(
                    set(row["tasks"]) & {"show_that", "prove", "explain_justify"}
                ),
                "parameter_analysis": item["family"] in ("parameter", "calibration"),
            }
            for p, t in zip(row["parts"], tasks):
                p["tasks"] = t
            operation = item.get("task", {}).get("op")
            path = claims[uid] or ([operation] if operation else [])
            candidate = dict(
                **row,
                math_objects=objects,
                solution_operations=path,
                text=requests[uid]["student_text"].split("drawn to scale.")[-1],
            )
            res = tei(s, "check_originality_risk", candidate=candidate)
            risks[uid] = [
                res["risk"],
                res["structure_evidence"]["level"],
                res["reasons"],
            ]
            edges = row["dependency_edges"]
            ind = max(Counter(v for _, v, _ in edges).values(), default=0)
            kind = (
                "mcq"
                if uid.startswith("A")
                else "exam1_written"
                if n == "1"
                else "exam2_er"
            )
            specs.append(
                {
                    "question_type": kind,
                    "dependency_in_degree": ind,
                    "has_figure": row["has_figure"],
                    "n_steps": max(1, len(tasks)),
                    "area_of_study": row["area_of_study"],
                }
            )
            ids.append(uid)
            if uid == "B5" and "program" in edition["figures"]["B1"]:
                program = edition["figures"]["B1"]["program"]
                objects = objects + [
                    "inverse" if program["inverse"] else "differentiate",
                    program["target"],
                ]
            if item["family"] == "substitution":
                sub = edition["figures"]["B1"]["opening"]
                objects = objects + [
                    sub["basis"],
                    "direct" if sub["direct"] else "inverse",
                ]
            plans[uid] = [
                objects,
                tasks,
                [p["marks"] for p in row["parts"]],
                [(u[-1], v[-1]) for u, v, _ in edges],
                row["has_figure"],
                operation,
                item.get("operator_path", []),
            ]
        summaries[n] = tei(s, "check_blueprint_conformance", paper=packet)
    diff = service("difficulty", specs)
    require(all(i["contract_version"] == Q["math"] for i in diff), "difficulty version")
    stats = dict(zip(ids, diff, strict=True))
    estimates = {}
    for n in "12":
        pairs = [
            (row["marks"], stats[row["id"]]["estimated_facility"])
            for row in read(root, "structure-" + n)["items"]
            if not row["id"].startswith("A")
        ]
        estimates[n] = sum(m * v for m, v in pairs) / sum(m for m, v in pairs)
    for n, summary in summaries.items():
        require(summary["reference_papers"] == 6, "reference size")
    out = {
        "conformance": summaries,
        "risk": risks,
        "plans": plans,
        "difficulty": stats,
        "estimates": estimates,
        "operations": dict(claims),
    }
    put(root / "assessment.json", out)
    return out


def adjudicate(root, edition, report, requests):
    from exchange import migrate

    secondary = report["secondary"]
    frozen = read(root, "native2-first")
    require(
        digest(frozen) == secondary["response"] and secondary["commit"] == ARCH,
        "prediction drift",
    )
    byid = {q["id"]: q for q in edition["mc"] + edition["questions"]}
    ledger = []
    annotations = []
    problems = set()
    for n, pack in enumerate(frozen, 1):
        packet = migrate(edition, report, n)
        put(root / f"exchange{n}.json", packet.model_dump())
        for q, pred in zip(packet.exam.questions, pack, strict=True):
            model = pred["input"]
            r = pred["result"]
            uid = q.id
            req = requests[uid]
            require(
                model["contract_version"] == Q["student"]
                and model["problem_id"] not in problems
                and model["problem_id"] == r["problem_id"]
                and model["marks"] == req["marks"]
                and model["student_stem"]
                and model["exam_instructions"],
                "identity",
            )
            problems.add(model["problem_id"])
            parts = model["question_parts"]
            require(
                [(v["label"], v["marks"]) for v in parts]
                == [(v["label"], v["marks"]) for v in req["parts"]]
                and all(
                    v["text"].endswith(z["text"])
                    for v, z in zip(parts, req["parts"], strict=True)
                ),
                "part alignment",
            )
            if q.curriculum.area == "substitution":
                t = edition["figures"]["B1"]["opening"]
                end = "1" if t["basis"] == "power" else "π/2"
                require(
                    "∫_(0)^(" + end + ")" in parts[1]["text"], "lost integration bound"
                )
            graph = req["visual_evidence"] or {}
            coords = [
                pt
                for figure in model["visual_evidence"]
                for pt in figure["trace_points"]
            ]
            require(
                coords
                == [
                    [float(x), float(y)]
                    for x, y in (graph.get("points") or graph.get("discrete_table", []))
                ],
                "coordinates",
            )
            match = next(i for i in secondary["items"] if i["id"] == uid)
            if q.options:
                require(
                    req["student_text"].endswith(model["student_stem"])
                    and model["options"] == req["options"],
                    "MC mismatch",
                )
            for i, v in enumerate(parts or [{"label": "main", "marks": 1}]):
                item = byid[uid]
                key = uid + "." + v["label"] if parts else uid
                criterion = item["parts"][i]["criteria"] if parts else [item["key"]]
                require(len(criterion) == v["marks"], "rubric")
                review = next(t for t in report["parts"] if t["id"] == key)
                ledger.append(
                    {
                        "id": key,
                        "marks": v["marks"],
                        "response": r["status"],
                        "obligation": r["obligation_id"],
                        "author": review["author_status"],
                        "rubric": digest(criterion),
                        "credit": match["credit"] if not parts else 0,
                        "decision": match["decision"]
                        if not parts
                        else "MANUAL"
                        if r["parts_solved"]
                        else "UNVERIFIED",
                    }
                )
            annotations.append(
                {
                    "id": uid,
                    "coordinates": len(coords),
                    "formula_fragments": len(model["mathematical_expressions"]),
                    "uses": [t["uses"] for t in parts],
                    "visible_input": digest(model),
                }
            )
    require(
        sum(i["marks"] for i in ledger) == 120 and len(ledger) == len(report["parts"]),
        "ledger",
    )
    assess = measure(root, edition, requests)
    marks = sum(i["credit"] for i in ledger)
    require(marks == secondary["verified_marks"], "grade drift")
    report["qualification"] = {
        "protocol": Q["version"],
        "release": "HOLD",
        "verified_marks": marks,
        "unverified_marks": 120 - marks,
        "parts": ledger,
        "reconstruction": annotations,
        "semantic_review": "PENDING",
        "assessment": digest(assess),
        "raw": digest(frozen),
    }
    put(root / "qualification.json", report["qualification"])


def controls(root, m, seed):
    from conformance import score
    from readback import extract

    root.mkdir()
    edition, binding = publish(root, seed, m["source"], "rates")
    requests = {}
    for n in "12":
        requests.update(extract((root / f"exam{n}-student.pdf").read_bytes()))
    author_checks(root, edition, m)
    put(root / "written.json", read(root, "author-written-precheck"))
    score(root, edition, {"state": "pending"}, requests)
    measure(root, edition, requests)
    return {"binding": binding}


def batch(name):
    require(re.fullmatch("[a-zA-Z0-9_-]+", name), "batch name")
    base = HOME / name
    m = open_batch(base, integrated=True)
    results = []
    for arm in "CBA":
        prior = set()
        legacy = set()
        parent = base / arm
        parent.mkdir()
        for seed in Q["seeds"]:
            for attempt in range(2):
                tick = time.monotonic()
                root = parent / str(seed + 10000 * attempt)
                info = {**m, "source": {**m["source"], "arm": arm}}
                row = {
                    "arm": arm,
                    "seed": seed,
                    "attempt": attempt,
                    "folder": root.name,
                }
                again = False
                try:
                    func = stage if arm == "C" else controls
                    proof = func(root, info, int(root.name))
                    data = read(root, "assessment")
                    patterns = read(root, "patterns")
                    plans = data["plans"]
                    row.update(
                        proof,
                        questions=len(plans),
                        repeat=sum(digest(v) in prior for v in plans.values()),
                        prior_rule_repeat=sum(
                            digest(v) in legacy for v in patterns.values()
                        ),
                        risk=Counter(v[0] for v in data["risk"].values()),
                        estimates=data["estimates"],
                        blueprints={
                            n: t["summary"] for n, t in data["conformance"].items()
                        },
                    )
                    if arm == "C":
                        ledger = read(root, "qualification")
                        row.update(
                            verified=ledger["verified_marks"],
                            author=Counter(i["author"] for i in ledger["parts"]),
                        )
                    prior.update(digest(v) for v in plans.values())
                    legacy.update(digest(v) for v in patterns.values())
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    ArithmeticError,
                    RuntimeError,
                    KeyError,
                    IndexError,
                    AssertionError,
                    subprocess.SubprocessError,
                ) as exc:
                    import traceback

                    row.update(error=str(exc), failed=True)
                    put(root / "failure.json", {"trace": traceback.format_exc()})
                    again = (
                        isinstance(exc, ValueError)
                        and not (root / "first.json").exists()
                        and (
                            not (root / "edition.json").exists()
                            or str(exc).startswith("author ")
                        )
                    )
                row["seconds"] = time.monotonic() - tick
                results.append(row)
                put(root / "outcome.json", row)
                print(
                    arm,
                    seed,
                    attempt,
                    row.get("verified"),
                    row.get("error"),
                    flush=True,
                )
                if not again:
                    break
    put(base / "summary.json", results)


if __name__ == "__main__":
    batch(sys.argv[1])
