"""Private reviewer export of the completed study. Never publish or send to a solver."""

import csv
import io
import re
import sys
import zipfile

from audit import inspect, read
from bridge import compare_shadow
from engines import HOME, NATIVE, digest, require
from press import put


def export(name):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "unsafe name")
    out = HOME / name
    out.mkdir(exist_ok=False)
    cards = []
    for arm, title in zip(
        "BCAD", ["知识驱动", "减少图形", "基线对照", "扩展组合"], strict=True
    ):
        source = HOME / "KI-01" / arm if arm != "D" else HOME / "KI-portfolio-01"
        for t in read(source, "summary"):
            p = source / str(t["seed"])
            e, r = inspect(p, t["report"])
            grade = read(p, "native2-review")
            require(
                dict(compare_shadow(p, read(p, "native2-first"), e, r), commit=NATIVE)
                == grade
                and read(p, "written") == r["written"],
                "evidence drift",
            )
            folder = arm + p.name
            target = out / folder
            target.mkdir()
            for f in [
                *p.glob("*.pdf"),
                *p.glob("*.typ"),
                *[
                    p / (k + ".json")
                    for k in (
                        "edition",
                        "review",
                        "written",
                        "result",
                        "requests",
                        "first",
                        "native2-first",
                        "native2-review",
                        "structure-1",
                        "structure-2",
                        "conformance",
                    )
                ],
            ]:
                put(target / f.name, f.read_bytes())
            stream = io.StringIO(newline="")
            writer = csv.DictWriter(stream, fieldnames=list(r["parts"][0]))
            writer.writeheader()
            writer.writerows(r["parts"])
            put(target / "parts.csv", stream.getvalue().encode("utf-8-sig"))
            links = " ".join(
                f'<a href="{folder}/{file}">{caption}</a>'
                for file, caption in [
                    ("exam1-student.pdf", "卷一学生"),
                    ("exam1-teacher.pdf", "卷一教师"),
                    ("exam2-student.pdf", "卷二学生"),
                    ("exam2-teacher.pdf", "卷二教师"),
                    ("reference.pdf", "公式表"),
                    ("response.pdf", "答题卡"),
                    ("parts.csv", "逐小问"),
                    ("native2-review.json", "复测"),
                    ("edition.json", "版本"),
                    ("review.json", "首测与复算"),
                ]
            )
            cards.append(
                f"<article><b>{folder} · {title}</b><p>首测 {r['verified_marks']}/120　复测 {grade['verified_marks']}/120<br>局部复算涉及 {t['written']['SUBCLAIMS_CHECKED']}/100 分</p>{links}</article>"
            )
    for k in ["comparison", "secondary"]:
        put(out / (k + ".json"), (HOME / "KI-01" / (k + ".json")).read_bytes())
    html = (
        """<!doctype html><html lang="zh"><meta charset="utf-8"><title>OLYMPUS · 教师审阅</title>
    <style>body{margin:5% auto;width:90%;max-width:1120px;color:#16343a;background:#f6f6ef;font:16px/1.7 system-ui}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(295px,1fr));gap:16px}article{padding:23px;background:white;border-top:4px solid #246860}b{font-size:21px}a{display:inline-block;color:#12595a;margin:0 12px 5px 0}strong{color:#9a3c18}</style>
    <strong>ATHENA　 /　 INTERNAL REVIEW　 /　 HOLD</strong>
    <h1>Mathematical Methods · 整卷审阅</h1>
    <p>从 B401 开始，和 C401 对照卷二第五道长题的图形作用。A 组重放历史版本。D 组仅用于探索。<br>首测和复测均使用学生卷，分别计分。局部复算不代表整题正确。逐小问表保留首测，复测按整题列出。<br><strong>D919 卷一第 2 题的独立解答误判渐近线，未计分。所有试卷仅限内部研究，含教师答案，请勿发给学生或求解器。</strong></p>
    <a href="comparison.json">蓝图与重复率</a><a href="secondary.json">难度与相似度</a><a href="sha256.json">校验清单</a><main>"""
        + "".join(cards)
        + "</main></html>"
    )
    put(out / "index.html", html.encode())
    hashes = {
        f.relative_to(out).as_posix(): digest(f.read_bytes())
        for f in out.rglob("*")
        if f.is_file()
    }
    hashes["sha256.json"] = put(out / "sha256.json", hashes)
    path = out.with_suffix(".zip")
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        for file in hashes:
            z.write(out / file, file)
    with zipfile.ZipFile(path) as z:
        require(
            set(z.namelist()) == set(hashes)
            and all(digest(z.read(k)) == v for k, v in hashes.items()),
            "archive mismatch",
        )
    print(path, len(hashes), digest(path.read_bytes()))


if __name__ == "__main__":
    export(sys.argv[1])
