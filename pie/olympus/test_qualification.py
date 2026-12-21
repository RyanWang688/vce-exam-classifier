"""Live HTTP qualification checks. Separate from all mock and historical tests."""

import json
import threading
import unittest
import uuid
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from adapter import ReviewStudio, Store
from audit import read
from bundle import AuthorQuestion, ExamBundle
from engines import HOME, LIVE, canonical, digest


@unittest.skipUnless(LIVE, "requires the real pinned qualification runtime")
class Qualification(unittest.TestCase):
    def test_live(self):
        path = HOME / ("qualified-http-" + uuid.uuid4().hex)
        print(path, flush=True)
        db = Store(path)
        teacher = db.account("reviewer", "teacher")
        student = db.account("student", "student")
        other = db.account("other", "teacher")
        with ThreadingHTTPServer(("127.0.0.1", 0), ReviewStudio) as app:
            app.store = db
            threading.Thread(target=app.serve_forever, daemon=True).start()

            def api(action, args, token=teacher, status=200):
                host = "127.0.0.1:" + str(app.server_port)
                con = HTTPConnection(host, timeout=50)
                con.request(
                    "POST",
                    "/api/olympus/v2",
                    body=canonical({"action": action, "args": args}),
                    headers={
                        "Content-Type": "application/json",
                        "Origin": "http://" + host,
                        "Authorization": "Bearer " + token,
                    },
                )
                response = con.getresponse()
                raw = response.read()
                con.close()
                self.assertEqual(response.status, status)
                if status == 200:
                    return raw if raw.startswith(b"%PDF") else json.loads(raw)

            try:
                request = {
                    "seed": 401,
                    "domain": "rates",
                    "focus": "sin",
                    "difficulty": "stretch",
                    "variant": 0,
                }
                api("generate", request, student, 403)
                api("generate", dict(request, focus="invalid"), status=422)
                job = api("generate", request)
                self.assertEqual(api("generate", request), job)
                db.work(once=True)
                print(api("list", {}), flush=True)
                api("detail", job, other, 403)
                item = api("detail", job)
                base = dict(**job, binding=item["binding"])
                data = api("bundle", base)
                exam = ExamBundle.model_validate_json(canonical(data))
                q = exam.papers[1].exam.questions[0]
                AuthorQuestion(
                    question=q,
                    edition=exam.edition,
                    fingerprint=digest([exam.edition, q.model_dump()]),
                )
                data["evidence"]["independent_credit"] = 120
                with self.assertRaises(ValueError):
                    ExamBundle.model_validate_json(canonical(data))
                for name in (
                    "exam1-student",
                    "exam1-teacher",
                    "exam2-student",
                    "exam2-teacher",
                    "reference",
                    "response",
                ):
                    self.assertEqual(
                        api("artifact", dict(**job, name=name))[:4], b"%PDF"
                    )
                    api("artifact", dict(**job, name=name), student, 403)
                args = dict(**base, slot="A1")
                api(
                    "item_review", dict(**args, note="Check wording", decision="REVISE")
                )
                self.assertEqual(len(api("detail", job)["item_history"]), 1)
                api("grade", dict(args, binding="wrong", value="A"), status=422)
                api("grade", dict(args, value="A"), student, 403)
                api("grade", dict(args, value="Z"), status=422)
                self.assertEqual(
                    sum(api("grade", dict(args, value=k))["credit"] for k in "ABCDE"), 1
                )
                for operation in ["approve", "publish", "assign"]:
                    api(operation, base, status=403)
                alt = api("replace", dict(**args, nonce=99))
                db.work(once=True)
                print(api("list", {}), flush=True)
                new = api("detail", alt)
                self.assertNotEqual(new["binding"], base["binding"])
                self.assertFalse(new["item_history"])
                api("bundle", dict(**alt, binding=base["binding"]), status=422)
                self.assertTrue(api("assignments", {}, student)["hold"])
                self.assertEqual(
                    Store(path).call(teacher, "detail", job)["binding"], exam.edition
                )
                self.assertEqual(len(list(path.glob("*/paper/bundle.json"))), 2)
                self.assertEqual(
                    read(next(path.glob("*/paper")), "qualification")["release"], "HOLD"
                )
            finally:
                app.shutdown()

    def test_worker_contract(self):
        import sys
        from base64 import b64encode

        import coverage
        from audit import inspect
        from bundle import schemas
        from engines import ARCH, HERE, prepare, run

        prepare(ARCH)
        root = HOME / "Final-Q1/C/5549"
        edition, r = inspect(root, read(root, "outcome")["report"])
        cov = coverage.Coverage.current()

        def call(mode, payload):
            dest = str(HOME / ("qualification-trace-" + uuid.uuid4().hex))
            bootstrap = """import coverage,sys,runpy
c=coverage.Coverage(source=[sys.argv[1]],data_file=sys.argv[2],config_file=False)
sys.argv=sys.argv[3:]
c.start()
runpy.run_path(sys.argv[0],run_name="__main__")
c.stop()
c.save()"""
            args = (
                ["student_v2.py", "unified"]
                if mode == "pdf"
                else ["worker.py", mode, ARCH]
            )
            result = json.loads(
                run(
                    [
                        sys.executable,
                        "-I",
                        "-B",
                        "-c",
                        bootstrap,
                        str(HERE),
                        dest,
                        str(HERE / args[0]),
                        *args[1:],
                    ],
                    HOME / ARCH,
                    canonical(payload),
                    160,
                )
            )
            if cov:
                data = coverage.CoverageData(basename=dest)
                data.read()
                cov.get_data().update(data)
            return result

        for name, model in schemas(call("identity", {})).items():
            self.assertEqual(model, read(HERE / "contracts-v1", name + ".schema"))
        self.assertIsNone(
            call("difficulty", [{"question_type": "mcq"}])[0]["estimated_facility"]
        )
        sub = {
            "question_id": "A1",
            "part_id": "a",
            "content_version": 2,
            "student_expr_raw": "1",
        }
        grade = call(
            "grade", {"registry": r["archimedes"]["registry"], "submission": sub}
        )
        self.assertEqual(grade["status"], "requires_human_review")
        checks = call(
            "written",
            {
                "binding": digest(edition),
                "questions": edition["questions"][:1],
                "figures": edition["figures"],
                "graphs": {},
                "edges": {},
            },
        )
        self.assertEqual([v["status"] for v in checks], ["SUBCLAIMS_CHECKED"] * 2)
        docs = [
            b64encode((root / f"exam{n}-student.pdf").read_bytes()).decode()
            for n in "12"
        ]
        # This repeat is a transport test only. The first frozen output remains the sole qualification evidence.
        packet = call("pdf", docs)
        for new, old in zip(packet, read(root, "native2-first"), strict=True):
            for x, y in zip(new, old, strict=True):
                self.assertEqual(
                    x["input"]["question_parts"], y["input"]["question_parts"]
                )
                self.assertEqual(x["result"]["status"], y["result"]["status"])
                self.assertFalse(
                    set(x["input"])
                    & {"key", "answers", "rubric", "solution", "binding", "seed"}
                )
