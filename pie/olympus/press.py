"""Render internal Typst only. Never compile uploaded or student source."""

import random
import re
from pathlib import Path

import pymupdf
from choices import build
from engines import LOCK, canonical, digest, require
from longform import investigations
from vce_pie.oracle import written_exam as first
from vce_pie.oracle.evidence_policy import derive
from vce_pie.oracle.logos import Rules
from vce_pie.oracle.print_review import preflight
from vce_pie.oracle.virtuoso import block, book, cover, group, inserts, render


def put(path, data):
    raw = data if isinstance(data, bytes) else canonical(data)
    with Path(path).open("xb") as f:
        f.write(raw)
    return digest(raw)


def questions(seed, knowledge, domain, variant=0):
    raw = knowledge["rules"]
    rules = Rules(
        tuple((k, tuple(v)) for k, v in raw["unary"]), tuple(map(tuple, raw["product"]))
    ).audit()
    plan = first.outline(domain)[0][1]
    if "ki" in knowledge and knowledge.get("arm") != "A":
        from compose import budget

        plan = budget(knowledge["ki"], domain, seed)
    active = knowledge.get("arm") in ("B", "C") and "qualification" in knowledge
    if active:
        plan = (4, 6, 4, 4, 6, 8, 0)
    rejected = []
    for attempt in [plan] + [
        t for _, t in first.outline(domain) if t != plan and t[1] and t[4] and not t[6]
    ]:
        try:
            items, trace, proof = first.construct(
                seed, domain, rules, derive(0, 0), attempt
            )
            break
        except ValueError as exc:
            if active:
                raise
            rejected.append([attempt, str(exc)])
    else:
        raise ValueError(str(rejected))
    for _, q in items:
        if q.split:
            q.continuation = q.stem
    mc = build(random.Random(seed), knowledge["topics"])
    b, fig = investigations(random.Random(seed + 101))
    if "ki" in knowledge and knowledge.get("arm") != "A":
        from compose import adapt_mc, design
        from engines import ARCH, service

        pool = service("construct", {"seed": seed}, ARCH)
        fig["rejected"] = rejected
        adapt_mc(
            mc,
            seed,
            knowledge["ki"],
            pool,
            knowledge.get("avoid"),
            "advice" in knowledge,
        )
        b[4], fig["program"] = design(
            seed,
            knowledge["ki"],
            pool,
            "B" if active else knowledge.get("arm", "B"),
            knowledge.get("advice"),
        )
        if active:
            from investigation import build as opening

            short, fig["opening"] = opening(pool, seed, knowledge)
            items.insert(0, ("substitution", short))
        if knowledge.get("replace"):
            target = knowledge["replace"]
            alternate = build(
                random.Random(seed + target["nonce"]), knowledge["topics"]
            )
            i = int(target["slot"][1:]) - 1
            choice = next(t for t in alternate if t["family"] == target["family"])
            choice["id"] = mc[i]["id"]
            choice["task"]["id"] = choice["id"]
            mc[i] = choice
    if active and knowledge["arm"] == "C" and knowledge.get("difficulty_guided", True):
        predictions = service(
            "difficulty",
            [
                {
                    "question_type": "exam2_er",
                    "dependency_in_degree": 2,
                    "n_steps": count,
                }
                for count in (4, 5)
            ],
        )
        rates = [v["estimated_facility"] for v in predictions]
        require(None not in rates, "written difficulty missing")
        fig["demand"] = {"estimates": rates, "target": knowledge["target"]}
        if not variant and abs(rates[1] - knowledge["target"]) < abs(
            rates[0] - knowledge["target"]
        ):
            variant = 1 + seed % 2
    if variant:
        from longform import redesign

        b[3] = redesign(b[3], variant)
    require(
        [sum(q.total for _, q in items), len(mc), sum(q.total for q in b)]
        == LOCK["marks"],
        "budget",
    )
    return items, trace, proof, mc, b, fig


def mc_pages(mc):
    cells = []
    guides = []
    for i, row in enumerate(mc, 1):
        opts = ",".join(
            f"[*{letter}.*],[${v}$]"
            for letter, v in zip("ABCDE", row["choices"], strict=True)
        )
        cells.append(
            f"#block(breakable:false)[*Question {i}*\n\n{row['stem']}\n\n#grid(columns:(22pt,1fr),row-gutter:7pt,{opts})]"
        )
        ans = row["key"]
        reason = row["notes"][ord(ans) - 65]
        notes = "   ".join(
            f"{k} — {v}."
            for k, v in zip("ABCDE", row["notes"], strict=True)
            if k != ans
        )
        guides.append(f"*{i}   {ans}*   {reason}\n\n#text(size:10pt)[{notes}]")
    pages = group(cells[:18], 3) + group(cells[18:], 2)
    pages[0] = (
        "#heading[Section A][20 marks]\nChoose one response for each question. Each correct answer earns one mark.\n\n"
        + pages[0]
    )
    return pages, group(guides, 5)


def inventory(tag, family, q):
    prior = []
    parts = []
    for i, a in enumerate(q.parts):
        uid = tag + chr(97 + i)
        parts.append(
            {
                "id": uid,
                "prompt": a.prompt,
                "marks": len(a.criteria),
                "criteria": list(a.criteria),
                "earlier": prior.copy(),
                "lines": a.lines,
            }
        )
        prior.append(uid)
    return {
        "id": tag,
        "family": family,
        "context": q.stem,
        "continuation": q.continuation,
        "split": q.split,
        "note": q.note,
        "parts": parts,
    }


def publish(root, seed, knowledge, domain, variant=0):
    items, trace, proof, mc, b, fig = questions(seed, knowledge, domain, variant)
    names = ["geometry", "trigonometry", "probability", "calculus", "functions"]
    if "program" in fig:
        names[4] = "calibration"
    allq = [inventory(f"I{i}", k, q) for i, (k, q) in enumerate(items, 1)] + [
        inventory(f"B{i}", k, q)
        for i, (k, q) in enumerate(zip(names, b, strict=True), 1)
    ]
    pages, guides = mc_pages(mc)
    books = inserts()
    guide = "Each criterion earns one mark. Accept equivalent forms and valid alternative methods. Carry an earlier error forward only where the later argument remains valid. Do not award an accuracy mark for an impossible result."
    spans = []
    reviews = {}
    for num, qs in [(1, [q for _, q in items]), (2, b)]:
        front = (
            cover(num)
            .replace("[8],[40]", f"[{len(qs)}],[40]")
            .replace("PRACTICE EXAMINATION", "2026   PRACTICE EXAMINATION")
            .replace("Use approved technology", "Use approved CAS technology")
        )
        main = [front] + (pages if num == 2 else [])
        mark = (
            ["#heading[Section A][1 mark each]\n" + guides[0], *guides[1:]]
            if num == 2
            else []
        )
        pos = len(main) + 1
        for i, q in enumerate(qs, 1):
            if num == 1:
                spans.append((items[i - 1][0], pos, q.total))
            main.append(
                ("#heading[Section B][60 marks]\n" if num == 2 and i == 1 else "")
                + block(q, i)
            )
            pos += 1 + bool(q.split)
            mark.append((guide + "\n\n" if i == 1 else "") + block(q, i, True))
        for role, content, expected in [
            ("student", main, pos - 1),
            ("teacher", main + mark, pos - 1 + len(mark)),
        ]:
            key = f"exam{num}-{role}"
            title = f"Practice examination {num}"
            src = book(title, content)
            if role == "teacher":
                src = src.replace(
                    "#pagebreak()\n" + mark[0],
                    "#pagebreak()\n#heading[Teacher marking guide][]\n" + mark[0],
                )
            books[key] = src
            reviews[key] = expected
    rendered = {}
    audits = {}
    for key, source in books.items():
        data = render(source)
        pagescan = preflight(data)
        require(
            len(pagescan) == reviews.get(key, 1),
            f"{key} pages {len(pagescan)} vs {reviews.get(key, 1)}",
        )
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            txt = "\n".join(p.get_text() for p in doc)
            from xml.etree import ElementTree

            meta = list(ElementTree.fromstring(doc.get_xml_metadata()).itertext())
            require(
                len(meta) == 8
                and meta[:4]
                == ["Typst 0.14.0", "en-AU", str(len(doc)), "application/pdf"]
                and meta[-2:] == ["proof", "1.7"]
                and all(re.fullmatch("[A-Za-z0-9+/]{22}==", s) for s in meta[4:6]),
                "XMP",
            )
            require(not any(p.get_links() or p.first_widget for p in doc), "active PDF")
            require(
                not any(
                    doc.metadata.get(k)
                    for k in ["author", "subject", "keywords", "title"]
                ),
                "metadata",
            )
            if "student" in key:
                require(
                    not re.search(
                        "marking guide|marking advice|award |credit equivalent",
                        txt,
                        re.IGNORECASE,
                    ),
                    "leak",
                )
                require(
                    [int(x) for x in re.findall(r"Question (\d+)\n", txt)]
                    == (
                        list(range(1, len(items) + 1))
                        if key == "exam1-student"
                        else list(range(1, 21)) + list(range(1, 6))
                    ),
                    "numbers",
                )
            if "teacher" in key:
                tail = txt.split("Teacher marking guide")[-1]
                require(
                    tail.count("\n1 mark\n") == (40 if "exam1" in key else 60),
                    "criteria",
                )
        audits[key] = {
            "pdf": put(root / (key + ".pdf"), data),
            "source": put(root / (key + ".typ"), source.encode()),
            "pages": pagescan,
        }
        rendered[key] = (source, data, pagescan)
    # Use the actual first paper. Check teacher criterion counts separately above.
    from vce_pie.oracle.olympus_visible import recover
    from vce_pie.oracle.singularity_visible import visible

    pdf = rendered["exam1-student"][1]
    maps, _ = recover(pdf)
    require(
        tuple(tuple(row[i] for i in range(1, 7)) for row in maps) == trace["maps"],
        "maps",
    )
    require(
        all(
            abs(x - y) < 1e-8
            for x, y in zip(visible(pdf)["density"], proof["numeric"], strict=True)
        ),
        "density",
    )
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for tag, pos, _ in spans:
            if tag == "density":
                first.check_context(doc[pos - 1].get_text(), doc[pos].get_text())
            if tag == "claim":
                require(
                    first.visible_values(doc[pos - 1].get_text()) == trace["answers"],
                    "claim",
                )
    curves = [c for page in audits["exam2-student"]["pages"] for c in page["curves"]]
    h = fig["vertex"][1]
    require(
        len(curves)
        == 1 + int(fig.get("program", {}).get("graph", {}).get("role") == "essential")
        and all(
            abs(a - b) < 0.001
            for a, b in zip(curves[0], [-h / fig["root"] ** 2, 0, h], strict=True)
        ),
        "graph",
    )
    manifest = {
        "protocol": LOCK["protocol"],
        "engines": {
            **LOCK,
            "TITAN": knowledge["ki"]["commit"],
            "NEXUS": knowledge.get("backend", LOCK["NEXUS"]),
        }
        if "ki" in knowledge
        else LOCK,
        "seed": seed,
        "variant": variant,
        "domain": domain,
        "knowledge": knowledge,
        "questions": allq,
        "mc": mc,
        "figures": {"B1": fig, "finite": trace["maps"]},
        "publications": audits,
    }
    return manifest, put(root / "edition.json", manifest)
