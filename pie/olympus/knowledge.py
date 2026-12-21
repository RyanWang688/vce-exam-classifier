"""Pinned, local-only TITAN service. No source PDF access."""

import io
import json
import os
import sys
import zipfile

from engines import HERE, HOME, LIVE, QUAL, require, run

PROTOCOL = json.loads((HERE / "ki_protocol.json").read_bytes())
if LIVE:
    PROTOCOL.update(titan=QUAL["titan"], data=QUAL["data"])
REF = PROTOCOL["titan"]


def connect():
    require("TITAN_KI_DATA" not in os.environ, "external data override")
    path = HOME / REF
    with zipfile.ZipFile(
        io.BytesIO(run(["git", "archive", "--format=zip", REF, "titan_ki"]))
    ) as archive:
        for item in archive.infolist():
            if item.is_dir():
                continue
            f = path / item.filename
            require(f.resolve().is_relative_to(path.resolve()), "package")
            f.parent.mkdir(parents=True, exist_ok=True)
            if not f.exists():
                with f.open("xb") as target:
                    target.write(archive.read(item))
            require(f.read_bytes() == archive.read(item), "KI drift")
        require(
            {f.relative_to(path).as_posix() for f in path.rglob("*") if f.is_file()}
            == {a.filename for a in archive.infolist() if not a.is_dir()},
            "extra files",
        )
    sys.path.insert(0, str(path))
    from titan_ki import service

    require(service.__file__ == str(path / "titan_ki/service.py"), "untrusted service")
    return service


def query(service, name, **args):
    response = service.call(name, args)
    require(
        response["data_class"] == "real_derived"
        and response["data_version"] == PROTOCOL["data"]
        and response["read_only"]
        and response["capability"] == name
        and response["status"] in ("ok", "empty"),
        "invalid KI envelope",
    )
    if LIVE:
        require(
            response["api_version"] == QUAL["api"] and response["status"] == "ok",
            "incompatible knowledge",
        )
    return response


def acquire():
    s = connect()
    graph = query(s, "get_curriculum_graph", subject="MM")["result"]
    out = {
        "commit": REF,
        "version": PROTOCOL["data"],
        "curriculum": graph["curriculum_version"],
        "exams": {},
    }
    for e in ("1", "2"):
        params = {
            "subject": "MM",
            "exam": e,
            "source_stratum": "vcaa_official",
            "curriculum_era": "sd2023",
        }

        def get(key, params=params):
            return query(s, "get_" + key, **params)["result"]

        scope = get("curriculum_constraints")
        require(all(k in graph["nodes"] for k in scope["areas_of_study"]), "graph")
        prior = get("exam_blueprint_priors")["blueprints"][0]
        require(
            prior["id"] == f"bp:MM:E{e}:vcaa_official:sd2023"
            and prior["metrics"]["total_marks"]["mean"] == 40 * int(e),
            "scope",
        )
        families = get("question_family_features")
        rows = get("cognitive_structure")["items"]
        rows = [r for r in rows if r["dependency"] is not None]
        fac = get("difficulty_evidence")["items"]
        summary = {}
        for area in scope["areas_of_study"]:
            vals = [
                r["observed_facility"]
                for r in fac
                if r["year"] >= 2023
                and (r.get("features") or {}).get("area_of_study") == area
                and r.get("observed_facility") is not None
            ]
            summary[area] = [
                len(vals),
                round(sum(vals) / len(vals), 4) if vals else None,
            ]
        out["exams"][e] = {
            "blueprint": prior["metrics"],
            "official": scope["exam_scope"],
            "areas": scope["areas_of_study"],
            "facility": summary,
            "visual": {
                p["area_of_study"]: p["figure_rate"]
                for p in get("visual_design_priors")["priors"]
            },
            "objects": families["object_counts"],
            "verbs": families["task_counts"],
            "dependency": sum(q["dependency"]["longest_chain"] for q in rows)
            / len(rows),
        }
    out["errors"] = {
        p["mechanism"]: p["statements"]
        for p in get("misconception_patterns")["patterns"]
    }
    out["marking"] = get("marking_patterns")["vcaa_mm_marks_by_task"]
    return out


def knowledge():
    from engines import author

    ki = acquire()
    prior = ki["exams"]["2"]["blueprint"]["aos_mark_share"]
    return {
        "rules": author(legacy=False)["rules"],
        "ki": ki,
        "topics": {
            k: prior["VCE.MM.U34.AOS" + n]["mean"]
            for k, n in zip(
                ("Functions", "Algebra", "Calculus", "Probability", "Statistics"),
                "12344",
                strict=True,
            )
        },
    }
