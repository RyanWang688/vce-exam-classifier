"""Local-only teacher and isolated student exports from immutable qualification outputs."""

import csv
import io
import re
import sys
import zipfile

import pymupdf
from audit import read
from bundle import build
from engines import HOME, QUAL, digest, require
from press import put


def archive(folder):
    entries = {
        x.relative_to(folder).as_posix(): digest(x.read_bytes())
        for x in folder.rglob("*")
        if x.is_file()
    }
    zpath = folder.with_suffix(".zip")
    with zipfile.ZipFile(zpath, "x", zipfile.ZIP_DEFLATED) as z:
        for path in entries:
            z.write(folder / path, path)
    with zipfile.ZipFile(zpath) as z:
        require({k: digest(z.read(k)) for k in z.namelist()} == entries, "zip drift")
    return {"files": len(entries), "sha256": digest(zpath.read_bytes())}


def raster(root):
    results = {}
    for n in "12":
        with (
            pymupdf.open(root / f"exam{n}-student.pdf") as student,
            pymupdf.open(root / f"exam{n}-teacher.pdf") as teacher,
        ):
            pages = []
            for i, page in enumerate(student):

                def pixels(p):
                    return digest(
                        p.get_pixmap(
                            matrix=pymupdf.Matrix(2, 2),
                            colorspace=pymupdf.csGRAY,
                            clip=pymupdf.Rect(0, 40, 595, 790),
                        ).samples
                    )

                h = pixels(page)
                require(
                    h == pixels(teacher[i])
                    and not page.first_annot
                    and not page.first_widget
                    and not page.get_links(),
                    "student/teacher or hidden content",
                )
                pages.append(h)
            results[n] = pages
    return results


def arm_stats(data, refs):
    rows = []
    for arm in "ABC":
        exposure = set()
        previous = set()
        for i, entry in enumerate(data[arm]):
            e, assess, pat = entry
            paths = {
                k: digest([v, assess["operations"].get(k, [])])
                for k, v in assess["plans"].items()
            }
            # Independent conservative sensitivity. Ignore wording, numeric coefficients and family names.
            coarse = {
                k: digest([v[0], v[2], v[3], v[4], v[5]])
                for k, v in assess["plans"].items()
            }
            row = {
                "arm": arm,
                "seed": e["seed"],
                "n": len(paths),
                "repeat": sum(v in exposure for v in paths.values()) if i else None,
                "coarse": sum(v in previous for v in coarse.values()) if i else None,
                "prior": pat["prior_rule_repeat"] if i else None,
                "prespecified": pat["repeat"] if i else None,
                "verified": pat.get("verified"),
                "risk": pat["risk"],
                "estimates": pat["estimates"],
                "exams": {},
            }
            for n in "12":
                a = assess["conformance"][n]
                measures = a["metrics"]
                expected = refs[n]["envelope"]
                comparison = {}
                for metric in (
                    "questions",
                    "cr_mean_leaf_parts",
                    "mark_share_with_figure",
                    "mark_share_context",
                    "distinct_tasks",
                    "top_task_question_share",
                    "cr_mean_longest_dependency_chain",
                ):
                    reference = expected[metric]
                    comparison[metric] = [
                        measures[metric],
                        reference["min"],
                        reference["max"],
                    ]
                row["exams"][n] = {
                    "verdict": a["summary"],
                    "observed_and_reference": comparison,
                }
            exposure.update(paths.values())
            previous.update(coarse.values())
            rows.append(row)
    return rows


def export(batch, name):
    require(all(re.fullmatch("[A-Za-z0-9_-]+", k) for k in (batch, name)), "folder")
    source = HOME / batch
    meta = read(source, "inputs")
    target = HOME / name
    target.mkdir()
    trials = read(source, "summary")
    data = {a: [] for a in "ABC"}
    panels = []
    for run in trials:
        if run.get("failed"):
            continue
        arm = run["arm"]
        p = source / arm / run["folder"]
        e = read(p, "edition")
        a = read(p, "assessment")
        require(
            digest(e) == run["binding"] and run == read(p, "outcome"), "cohort drift"
        )
        data[arm].append((e, a, run))
        if arm != "C":
            continue
        b = build(p, run["report"], meta)
        folder = target / p.name
        folder.mkdir()
        put(folder / "bundle.json", b.model_dump(mode="json"))
        put(folder / "print-audit.json", raster(p))
        for pub in e["publications"]:
            for ext in (".pdf", ".typ"):
                put(folder / (pub + ext), (p / (pub + ext)).read_bytes())
        for key in (
            "edition",
            "review",
            "assessment",
            "written",
            "qualification",
            "outcome",
            "native2-first",
            "native2-review",
            "first",
            "requests",
            "structure-1",
            "structure-2",
            "author-precheck",
            "author-written-precheck",
        ):
            put(folder / (key + ".json"), (p / (key + ".json")).read_bytes())
        report = read(p, "qualification")
        table = io.StringIO(newline="")
        writer = csv.DictWriter(table, fieldnames=list(report["parts"][0]))
        writer.writeheader()
        writer.writerows(report["parts"])
        put(folder / "parts.csv", table.getvalue().encode("utf-8-sig"))
        links = " ".join(
            f'<a href="{p.name}/{f}">{label}</a>'
            for f, label in [
                ("exam1-student.pdf", "卷一学生"),
                ("exam1-teacher.pdf", "卷一教师"),
                ("exam2-student.pdf", "卷二学生"),
                ("exam2-teacher.pdf", "卷二教师"),
                ("reference.pdf", "公式页"),
                ("response.pdf", "答题卡"),
                ("parts.csv", "逐问证据"),
                ("written.json", "局部复算"),
                ("native2-first.json", "匿名预测"),
                ("edition.json", "可编辑源"),
                ("assessment.json", "教学评价"),
                ("bundle.json", "整卷契约"),
            ]
        )
        panels.append(
            f"<article><b>Methods · {p.name}</b><p>独解确认 {report['verified_marks']}/120　待核实 {report['unverified_marks']} 分</p>{links}</article>"
        )
        if run["seed"] == QUAL["exhibit"] and run["attempt"] == 0:
            student = target / "Independent"
            student.mkdir()
            for f in (
                "exam1-student.pdf",
                "exam2-student.pdf",
                "reference.pdf",
                "response.pdf",
            ):
                put(student / f, (folder / f).read_bytes())
            put(target / "independent-manifest.json", archive(student))
            sheet = io.StringIO(newline="")
            log = csv.writer(sheet)
            log.writerow(
                [
                    "Item",
                    "Marks",
                    "Minutes",
                    "Correctness",
                    "Clarity",
                    "Demand",
                    "Fairness",
                    "Visual accuracy",
                    "Comments",
                ]
            )
            for row in report["parts"]:
                log.writerow([row["id"], row["marks"]] + [""] * 7)
            put(target / "review-form.csv", sheet.getvalue().encode("utf-8-sig"))
    comparison = arm_stats(data, meta["references"])
    put(target / "comparison.json", comparison)
    put(target / "attempts.json", trials)
    put(
        target / "versions.json",
        {
            k: meta[k]
            for k in ("checkout", "code", "lock", "runtime", "references", "package")
        },
    )
    page = (
        """<!doctype html><html lang=zh><meta charset=utf-8><title>Methods · 教师审阅</title><style>body{background:#f2f4f0;color:#173733;max-width:1040px;margin:5% auto;width:90%;font:16px/1.7 system-ui}article{background:white;padding:24px;border-top:4px solid #257265}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:16px}a{display:inline-block;margin:0 14px 7px 0;color:#006566}b{font-size:21px}strong{color:#914615}</style><strong>HOLD　/　内部审阅　/　含教师答案</strong><h1>Mathematical Methods · 完整试卷</h1><p>预登记首卷为 5549。独立数学审核只使用四份学生文件。教师先独立作答并记录耗时，再查看评分稿。参考卷仅提供匿名统计比较。<br>书面题的局部复算不计入独解得分。所有评分和难度仍需人工确认。</p><a href="Independent.zip">学生材料独立包</a><a href="review-form.csv">教师记录表</a><a href="comparison.json">匿名参考比较</a><a href="attempts.json">所有尝试</a><main>"""
        + "".join(panels)
        + "</main></html>"
    )
    put(target / "index.html", page.encode())
    put(
        target / "sha256.json",
        {
            f.relative_to(target).as_posix(): digest(f.read_bytes())
            for f in target.rglob("*")
            if f.is_file()
        },
    )
    print(target, archive(target))
    for k in data:
        entries = [r for r in comparison if r["arm"] == k]
        print(
            k,
            len(entries),
            sum(r["n"] for r in entries[1:]),
            [
                sum(r[m] or 0 for r in entries)
                for m in ("prespecified", "prior", "repeat", "coarse")
            ],
        )


if __name__ == "__main__":
    export(*sys.argv[1:])
