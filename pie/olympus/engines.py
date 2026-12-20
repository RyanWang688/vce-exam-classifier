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


def prepare():
    # Materialise only the pinned package. No working tree or benchmark.
    z = run(["git", "archive", "--format=zip", LOCK["NEXUS"], "engine/src/mie"])
    with zipfile.ZipFile(io.BytesIO(z)) as arc:
        for item in arc.infolist():
            if item.is_dir():
                continue
            dest = NX / item.filename
            require(dest.resolve().is_relative_to(NX.resolve()), "package path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(arc.read(item))
            require(dest.read_bytes() == arc.read(item), "package drift")
        require(
            {str(p.relative_to(NX).as_posix()) for p in NX.rglob("*") if p.is_file()}
            == {i.filename for i in arc.infolist() if not i.is_dir()},
            "extra package files",
        )
    return digest(z)


def author():
    cwd = Path(os.environ["OLYMPUS_AUTHOR"])
    require(
        run(["git", "rev-parse", "HEAD"], cwd).decode().strip() == LOCK["ATHENA"],
        "author SHA",
    )
    require(
        not run(["git", "status", "--porcelain", "--", "pie/src"], cwd), "dirty author"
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


def service(mode, data):
    return json.loads(
        run(
            [sys.executable, "-I", "-B", str(HERE / "worker.py"), mode, LOCK["NEXUS"]],
            NX,
            canonical(data),
            180,
        )
    )


if __name__ == "__main__":
    print(prepare(), flush=True)
    print(author(), flush=True)
    print(service("risk", []))
