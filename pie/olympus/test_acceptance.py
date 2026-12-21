"""Real replay, in separate directories. Trace isolated workers using generated materials and synthetic controls."""

import json
import os
import subprocess
import sys
import threading
import unittest
import uuid
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from adapter import ReviewStudio, Store
from audit import export, read
from engines import HERE, HOME, LOCK, NX, canonical
from pipeline import batch


class Acceptance(unittest.TestCase):
    def test_transport(self):
        path = HOME / ("transport-" + uuid.uuid4().hex)
        db = Store(path)
        token = db.account("teacher", "teacher")
        student = db.account("learner", "student")
        with ThreadingHTTPServer(("127.0.0.1", 0), ReviewStudio) as app:
            app.store = db
            threading.Thread(target=app.serve_forever, daemon=True).start()
            host = "127.0.0.1:" + str(app.server_port)

            def send(
                action, auth=token, path="/api/olympus/v2", origin="http://" + host
            ):
                c = HTTPConnection(host, timeout=8)
                method = "GET" if action is None else "POST"
                c.request(
                    method,
                    path,
                    body=None if action is None else canonical(action),
                    headers={
                        "Authorization": "Bearer " + auth,
                        "Origin": origin,
                        "Content-Type": "application/json",
                    },
                )
                r = c.getresponse()
                r.read()
                c.close()
                return r.status

            try:
                self.assertEqual(send(None, path="/olympus"), 200)
                self.assertEqual(send(None, path="/methods"), 200)
                self.assertEqual(send(None, path="/other"), 404)
                data = {"action": "list", "args": {}}
                self.assertEqual(send(data), 200)
                self.assertEqual(send(data, student), 403)
                self.assertEqual(send(data, origin="http://invalid"), 403)
                self.assertEqual(send(data, auth=""), 403)
                self.assertEqual(send({"role": "teacher"}), 422)
            finally:
                app.shutdown()
        j = db.call(token, "generate", {"seed": 0, "variant": 0, "domain": "rates", "focus": "mixed", "difficulty": "standard"})
        with db.db() as con:
            con.execute("update jobs set status='RUNNING'")
        db.recover()
        self.assertEqual(db.call(token, "retry", j), j)
        self.assertEqual(db.call(token, "list", {})[0]["status"], "DRAFT")

    def test_contract_edges(self):
        from exchange import MathematicalExpression as Expr

        i = Expr(op="integer", value=1)
        for op, args, val in [
            ("interval", [i, i], "[]"),
            ("vector", [i], None),
            ("piecewise", [Expr(op="case", args=[i, i])], None),
        ]:
            Expr(op=op, args=args, value=val)
        for op, args, val in [
            ("interval", [], "[)"),
            ("symbol", [i], "x"),
            ("sin", [], None),
            ("piecewise", [i], None),
            ("pi", [], 1),
        ]:
            with self.assertRaises(ValueError):
                Expr(op=op, args=args, value=val)

    @unittest.skipUnless(os.environ.get("OLYMPUS_FULL") == "1", "explicit real replay")
    def test_replay(self):
        folder = "replay-" + uuid.uuid4().hex
        print(folder, flush=True)
        batch(folder)
        export(folder)
        original = read(HOME / "methods-01", "summary")
        self.assertEqual(
            [q["binding"] for q in original],
            [q["binding"] for q in read(HOME / folder, "summary")],
        )
        self.assertEqual([q["seed"] for q in original], LOCK["seeds"])
        # Cover the worker in fresh isolated interpreters, separately from actual runs.
        import coverage

        cov = coverage.Coverage.current()
        if not cov:
            return
        from engines import ARCH, BRIDGE, NATIVE

        target = HOME / folder
        mc = read(target / "401", "edition")["mc"]
        tasks = [{**q["task"], "prompt": q["stem"], "notes": q["notes"]} for q in mc]
        probe = {
            "tasks": tasks,
            "graph": {"expression": "x", "points": [[0, 0], [1, 1]], "height": 0},
            "binding": "synthetic-test",
        }
        from base64 import b64encode

        from engines import digest

        paper = target / "401"
        edition = read(paper, "edition")
        written = {
            "binding": digest(edition),
            "questions": edition["questions"],
            "figures": edition["figures"],
            "graphs": {},
            "edges": {},
        }
        for mode, data in [
            ("written", written),
            (
                "calibration",
                dict(
                    written,
                    **{
                        k: read(HOME / "KI-01/B/401", "edition")[k]
                        for k in ("figures", "questions")
                    },
                ),
            ),
            (
                "native",
                [
                    b64encode(
                        (HOME / "KI-01/B/401" / f"exam{i}-student.pdf").read_bytes()
                    ).decode()
                    for i in (1, 2)
                ],
            ),
            (
                "separated",
                [
                    b64encode((paper / f"exam{i}-student.pdf").read_bytes()).decode()
                    for i in (1, 2)
                ],
            ),
            ("construct", {"seed": 401}),
            (
                "pdf",
                [
                    b64encode((paper / f"exam{i}-student.pdf").read_bytes()).decode()
                    for i in (1, 2)
                ],
            ),
            (
                "blind",
                [
                    {
                        "student_text": "What is the gradient of y = 2x + 1?",
                        "problem_id": "synthetic",
                    }
                ],
            ),
            ("risk", []),
            ("arch", probe),
            ("features", [{"text": "calculus"}]),
            ("feasible", [{"n": 4, "p_num": 1, "p_den": 2}]),
            ("structured", [q["task"] for q in read(target / "401", "edition")["mc"]]),
        ]:
            prefix = """import coverage,sys,runpy
trace=coverage.Coverage(source=[sys.argv[1]],data_file=sys.argv[2],config_file=False)
sys.argv=sys.argv[3:]
trace.start()
worker=runpy.run_path(sys.argv[0],run_name='__main__')
if sys.argv[1:2]==['structured']:
    for bad in [
        dict(op='unknown'),
        dict(op='binomial_prob',params=dict(p=2,n=3,k=2)),
        dict(op='indep_square_prob',params=dict(prob=-1)),
        dict(op='evaluate',params=dict(at=0),options=[1,1,2,3,4],key='A'),
        dict(op='evaluate',params=dict(at=['system',1,2])),
        dict(op='evaluate',params=dict(at=['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,['add',0,1]]]]]]]]]]])),
    ]:
        try:worker['author']('structured',[bad])
        except ValueError:continue
        raise AssertionError('invalid task')
    try:worker['author']('other',[])
    except ValueError:pass
    else:raise AssertionError('unknown route')
trace.stop()
trace.save()"""
            path = str(target / ("trace-" + mode))
            args = [str(HERE / "worker.py"), mode, LOCK["NEXUS"]]
            cwd = NX
            if mode in ("native", "separated"):
                cwd = HOME / (NATIVE if mode == "native" else BRIDGE)
                args = [str(HERE / "student_v2.py")] + (
                    ["native"] if mode == "native" else []
                )
            elif mode in ("arch", "construct", "written", "pdf", "calibration"):
                cwd = HOME / ARCH
                if mode == "calibration":
                    data["binding"] = digest(read(HOME / "KI-01/B/401", "edition"))
                    args[1] = "written"
                args[2] = ARCH
            raw = subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    prefix,
                    str(HERE),
                    path,
                    *args,
                ],
                cwd=cwd,
                input=canonical(data),
                timeout=120,
            )
            self.assertTrue(json.loads(raw))
            trace = coverage.CoverageData(basename=path)
            trace.read()
            cov.get_data().update(trace)
