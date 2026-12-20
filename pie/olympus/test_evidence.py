"""Check actual frozen evidence independently of live-generation acceptance."""

import os
import unittest
import uuid

from transfer import credit, numeric_credit


class Evidence(unittest.TestCase):
    def test_credit(self):
        row = {"id": "A1", "proved": True, "comparison": "MATCH", "marks": 1}
        proof = {"status": "verified", "question_id": "A1", "marks": 1}
        self.assertEqual(credit(row, proof), 1)
        self.assertEqual(credit(row, dict(proof, question_id="A2")), 0)
        self.assertEqual(credit(row, None), 0)
        part = {
            "id": "I1a",
            "prompt": "expected volume in litres",
            "criteria": ["$1/2$"],
        }
        check = {
            "status": "SUBCLAIMS_CHECKED",
            "tasks": [{"proof": {"computed": "1/2"}}],
        }
        row.update(id="I1.a", exact=r"\frac{1}{2}", units="L/min")

        def grade(result=row, task=part, record=check):
            return numeric_credit(result, task, "distribution", record)

        self.assertEqual(grade(), 1)
        flow = dict(
            part,
            prompt="Find the mean flow rate.",
            criteria=["$1/2$ litres per minute."],
        )
        self.assertEqual(numeric_credit(dict(row, units=""), flow, "claim", check), 0)
        self.assertEqual(numeric_credit(row, flow, "claim", check), 1)
        for update in [
            {"units": ""},
            {"exact": "1/0"},
            {"exact": "1/3"},
            {"marks": 2},
            {"proved": False},
        ]:
            self.assertEqual(grade(dict(row, **update)), 0)
        self.assertEqual(grade(task=dict(part, prompt="estimate")), 0)
        self.assertEqual(grade(record=dict(check, tasks=[])), 0)

    @unittest.skipUnless(os.environ.get("OLYMPUS_FULL") == "1", "local study")
    def test_bounds(self):
        from audit import read
        from engines import ARCH, HOME, digest, service

        edition = read(HOME / "methods-01/709", "edition")
        q = next(q for q in edition["questions"] if q["family"] == "parameter")

        def status():
            return service(
                "written",
                {
                    "binding": digest(edition),
                    "questions": [q],
                    "figures": {},
                    "edges": {},
                    "graphs": {},
                },
                ARCH,
            )[1]["status"]

        self.assertEqual(status(), "SUBCLAIMS_CHECKED")
        part = q["parts"][1]
        part["prompt"] = part["prompt"].replace("_(0)", "_(-1)")
        self.assertEqual(status(), "CONFLICT")

    @unittest.skipUnless(os.environ.get("OLYMPUS_FULL") == "1", "local study")
    def test_archive(self):
        from pathlib import Path
        from shutil import copyfile

        import bridge
        import evaluation
        import portfolio
        import review_pack
        import study_ki
        from audit import read
        from engines import HOME

        root = HOME / ("recheck-" + uuid.uuid4().hex)
        root.mkdir()
        for arm in "ABC":
            prior = set()
            origin = HOME / "KI-01" / arm
            for item in read(origin, "summary"):
                folder = Path(arm) / str(item["seed"])
                p = root / folder
                p.mkdir(parents=True)
                source = HOME / "KI-01" / folder
                for f in source.iterdir():
                    if f.suffix in (".pdf", ".typ", ".json") and not f.name.startswith(
                        ("exchange", "native", "v2-")
                    ):
                        copyfile(f, p / f.name)
                actual = study_ki.result(p, {"report": item["report"]}, prior)
                for key, value in actual.items():
                    self.assertEqual(value, item[key])
            copyfile(origin / "summary.json", root / arm / "summary.json")
        evaluation.analyse(root)
        self.assertEqual(read(root, "secondary"), read(HOME / "KI-01", "secondary"))
        bridge.replay(root, bridge.NATIVE)
        for arm in "ABC":
            for item in read(root / arm, "summary"):
                key = Path(arm) / str(item["seed"])
                self.assertEqual(
                    read(root / key, "native2-review")["items"],
                    read(HOME / "KI-01" / key, "native2-review")["items"],
                )
        review_pack.export("review-check-" + uuid.uuid4().hex)
        for func in (review_pack.export, study_ki.experiment, portfolio.launch):
            with self.assertRaises(ValueError):
                func("../invalid")

    @unittest.skipUnless(
        os.environ.get("OLYMPUS_FULL") == "1",
        "real reprint against private frozen ledger",
    )
    def test_reprint(self):
        # Run both schedulers and the real publisher. Attach prior evidence only to
        # byte-identical editions. Never count this as a new solver experiment.
        from shutil import copyfile
        from unittest.mock import patch

        import portfolio
        import study_ki
        from audit import read
        from engines import HOME
        from press import publish

        def reprint(root, meta, seed):
            source = (
                HOME / "KI-01" / meta["arm"]
                if "arm" in meta
                else HOME / "KI-portfolio-01"
            ) / str(seed)
            old = read(source, "result")
            root.mkdir()
            _, binding = publish(root, seed, meta["source"], "rates")
            self.assertEqual(binding, old["binding"])
            names = ["review", "patterns", "first", "requests"]
            if "arm" not in meta:
                names.append("v2-review")
            for key in names:
                copyfile(source / (key + ".json"), root / (key + ".json"))
            return {"seed": seed, "report": old["report"], "binding": binding}

        for module, entry, base in [
            (study_ki, study_ki.experiment, "KI-01"),
            (portfolio, portfolio.launch, "KI-portfolio-01"),
        ]:
            name = "reprint-" + uuid.uuid4().hex
            with patch.object(module, "stage", reprint):
                entry(name)
            for folder in "ABC" if module == study_ki else [""]:
                before = read(HOME / base / folder, "summary")
                after = read(HOME / name / folder, "summary")
                self.assertEqual(
                    [(x["binding"], x["repeat"]) for x in before],
                    [(x["binding"], x["repeat"]) for x in after],
                )
