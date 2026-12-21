"""Pinned engines. Only the authorised ATHENA checkout runs the gateway."""

import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / "acceptance.json").read_text())
HOME = Path(os.environ["LOCALAPPDATA"]) / "ATHENA-Olympus"
NATIVE = "07266220d6618fb044d26e62a22aa804cbb93de8"
BRIDGE = "f7cced1b33396bc67d50bdcfa0900ec4fbe8221c"
PROFILE = os.environ.get("OLYMPUS_PROFILE")
# ADR-0001 D1: the unified profile reads every engine pin from one lock; the frozen Q1
# qualification profile keeps qualification.json untouched.
UNIFIED = PROFILE == "unified"
UNIFIED_LOCK = (
    json.loads((HERE.parents[1] / "olympus_platform" / "versions.lock.json").read_bytes())
    if UNIFIED
    else None
)
QUAL = (
    UNIFIED_LOCK["olympus"]
    if UNIFIED
    else json.loads((HERE / "qualification.json").read_bytes())
)
LIVE = PROFILE in ("qualification", "unified")
if LIVE:
    NATIVE = BRIDGE = QUAL["nexus"]
    LOCK.update(TITAN=QUAL["titan"], NEXUS=NATIVE)
NX = HOME / LOCK["NEXUS"]


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def digest(x):
    return hashlib.sha256(x if isinstance(x, bytes) else canonical(x)).hexdigest()


def run(args, cwd=HERE.parents[1], data=None, timeout=100):
    return subprocess.check_output(args, cwd=cwd, input=data, timeout=timeout)


def require(ok, why):
    if not ok:
        raise ValueError(why)


ARCH = NATIVE if LIVE else "12256503bdf006021d55edb2aa0805b612a1e35b"


def prepare(commit=LOCK["NEXUS"]):
    require(commit in (NATIVE, BRIDGE, ARCH, LOCK["NEXUS"]), "unsupported release")
    target = HOME / commit
    z = run(["git", "archive", "--format=zip", commit, "engine/src/mie"])
    with zipfile.ZipFile(io.BytesIO(z)) as arc:
        for item in arc.infolist():
            if item.is_dir():
                continue
            dest = target / item.filename
            require(dest.resolve().is_relative_to(target.resolve()), "package path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(arc.read(item))
            require(dest.read_bytes() == arc.read(item), "package drift")
        require(
            {
                str(p.relative_to(target).as_posix())
                for p in target.rglob("*")
                if p.is_file()
            }
            == {i.filename for i in arc.infolist() if not i.is_dir()},
            "extra package files",
        )
    return digest(z)


def frozen_rules():
    """Author rules frozen in the unified lock and re-audited in process (no corpus, no external paths)."""
    from vce_pie.oracle.logos import Rules

    raw = UNIFIED_LOCK["author_rules"]["rules"]
    Rules(
        tuple((k, tuple(v)) for k, v in raw["unary"]), tuple(map(tuple, raw["product"]))
    ).audit()
    return {"rules": raw, "provenance": UNIFIED_LOCK["author_rules"]["provenance"]}


def author(legacy=True):
    require(not LIVE or not legacy, "legacy classifier disabled")
    if UNIFIED:
        require(not legacy, "legacy classifier disabled")
        return frozen_rules()
    cwd = Path(os.environ["OLYMPUS_AUTHOR"])
    require(
        run(["git", "rev-parse", "HEAD"], cwd).decode().strip() == LOCK["ATHENA"],
        "author SHA",
    )
    require(
        not run(["git", "status", "--porcelain", "--", "pie/src"], cwd), "dirty author"
    )
    if not legacy:
        paths = [
            str(cwd / "pie/src"),
            os.environ["LOCALAPPDATA"] + "/athena-publishing-1",
            os.environ["TEMP"] + "/athena-oracle-ii-runtime",
        ]
        cmd = "import sys,json,dataclasses;sys.path.extend(json.loads(sys.argv[1]));from vce_pie.oracle.assessment_author import rules_for_author;print(json.dumps({'rules':dataclasses.asdict(rules_for_author())}))"
        return json.loads(
            run(
                [sys.executable, "-I", "-B", "-c", cmd, json.dumps(paths)],
                cwd,
                timeout=180,
            )
        )
    html = run(["git", "show", LOCK["TITAN"] + ":index.html"]).decode()
    rules = html[
        html.index("const TOPIC_RULES =") : html.index("function ruleText(text)")
    ]
    # Reviewed classifier source from the pinned commit, never data as code.
    js = (
        rules
        + """const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const tally={};for(const row of rows){const topic=ruleTopic('Mathematical Methods','',row);
    if(topic)tally[topic]=(tally[topic]||0)+1}console.log(JSON.stringify(tally))"""
    )
    cmd = """import sys,json,subprocess,dataclasses
sys.path.extend(json.loads(sys.argv[1]))
from vce_pie.oracle.exam_learning import authorised,dataset
from vce_pie.oracle.assessment_author import rules_for_author
r=rules_for_author()
rows,papers=dataset(authorised(),True)
texts=[' '.join(t.words) for t in rows if t.words]
counts=json.loads(subprocess.check_output(['node','-e',sys.stdin.read()],input=json.dumps(texts).encode(),timeout=30))
print(json.dumps(dict(rules=dataclasses.asdict(r),topics=counts,papers=len(papers),tasks=len(texts))))"""
    paths = [
        str(cwd / "pie/src"),
        os.environ["LOCALAPPDATA"] + "/athena-publishing-1",
        os.environ["TEMP"] + "/athena-oracle-ii-runtime",
    ]
    result = json.loads(
        run(
            [sys.executable, "-I", "-B", "-c", cmd, json.dumps(paths)],
            cwd,
            js.encode(),
            180,
        )
    )
    require(result["topics"] and result["tasks"] > 0, "no TITAN assignments")
    result["classifier"] = digest(rules.encode())
    return result


def service(mode, data, commit=LOCK["NEXUS"]):
    require(commit in (NATIVE, BRIDGE, ARCH, LOCK["NEXUS"]), "unsupported release")
    return json.loads(
        run(
            [sys.executable, "-I", "-B", str(HERE / "worker.py"), mode, commit],
            HOME / commit,
            canonical(data),
            180,
        )
    )


if __name__ == "__main__":
    print(prepare(), flush=True)
    print(author(), flush=True)
    print(service("risk", []))
