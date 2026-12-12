import importlib.util
import random
import re
import unittest

from vce_pie.oracle.lineage import Dependencies


class Impact(unittest.TestCase):
    def test_foreign_and_ambiguous(self):
        r = {
            "record_id": "a" * 12 + ":A:1",
            "document": {"sha256": "a" * 64},
            "contract": "question-record/v1",
            "contract_minor": 2,
            "dataset": {"set": "dev"},
            "parser": {"commit": "pin"},
            "formulas": [],
        }
        with self.assertRaises(ValueError):
            Dependencies([r, r])
        d = Dependencies([r])
        d.bind("pdf", {r["record_id"]})
        with self.assertRaises(ValueError):
            d.apply(
                [
                    {
                        "event": "inserted",
                        "record_id": r["record_id"],
                        "occurrence_id": "a" * 16 + ":1",
                        "set": "unknown",
                        "from": {"parser_commit": "pin"},
                    }
                ]
            )
        self.assertIn("pdf", d.stale)


@unittest.skipUnless(
    importlib.util.find_spec("typst"), "requires offline publishing runtime"
)
class Print(unittest.TestCase):
    def test_visible_and_hidden(self):
        from vce_pie.oracle.print_review import pdf, preflight, solve_area
        from vce_pie.oracle.virtuoso import assemble, render

        src = assemble()["exam-1"]
        self.assertEqual(solve_area(render(src)), (1, 7, 72))
        with self.assertRaises(ValueError):
            solve_area(render(src.replace("2x^2 - 16x", "2x 2 - 16x")))
        doc = pdf.open(stream=render(src), filetype="pdf")
        doc[0].insert_text((100, 200), "1", render_mode=3)
        with self.assertRaises(ValueError):
            preflight(doc.tobytes())

    def test_full_editions(self):
        from vce_pie.oracle.print_review import preflight
        from vce_pie.oracle.virtuoso import assemble, render

        for i, focus in enumerate(["area", "inverse", "level"]):
            books = assemble(17 + i, focus, 27 + i)
            for name, src in books.items():
                self.assertNotRegex(src, r"[_^][a-z0-9]+\(")
                self.assertEqual(
                    len(preflight(render(src))),
                    {
                        "exam-1": 9,
                        "exam-2": 18,
                        "marking-1": 4,
                        "marking-2": 7,
                        "reference": 1,
                        "response": 1,
                    }[name],
                )
            self.assertNotIn("Marking advice", books["exam-2"])
        with self.assertRaises(ValueError):
            assemble(capacity=32)

    def test_answer_alignment(self):
        from vce_pie.oracle.print_review import pdf
        from vce_pie.oracle.virtuoso import assemble, construct, render

        s = assemble()
        # Manual key from the rendered student forms (development regression only).
        d = pdf.open(stream=render(s["marking-2"]), filetype="pdf")
        self.assertEqual(
            "".join(
                re.findall(r"(?m)^\d+\s+([A-E])\b", d[0].get_text() + d[1].get_text())
            ),
            "ACAADBEBCDECCEACDEDC",
        )
        for i in range(25):
            q = construct(random.Random(i), "area")
            m = re.search(r"(\d*)x\^2 - (\d+)x \+ (\d+)", q.stem)
            a, b, c = int(m[1] or 1), int(m[2]), int(m[3])
            import math
            from fractions import Fraction

            delta = b * b - 4 * a * c
            value = Fraction(delta * math.isqrt(delta), 6 * a * a)
            self.assertIn("=" + str(value) + "$", q.parts[-1].criteria[-1])

    def test_math_specimen(self):
        from vce_pie.oracle.print_review import preflight
        from vce_pie.oracle.virtuoso import book, render

        src = book(
            "Mathematics",
            [
                "Structural test for limits, matrix entries and nested fractions.\n\n$ lim_(x -> 0) (sin x)/x = 1 quad mat(1,2;3,4) quad integral_0^pi sqrt(1+x^2)/(1+1/x) dif x $"
            ],
        )
        self.assertEqual(len(preflight(render(src))), 1)


class DevelopmentCAS(unittest.TestCase):
    """Independent derivations from transcribed student conditions, not blind validation."""

    def test_written(self):
        import sympy as s

        x, m = s.symbols("x m", real=True)
        self.assertEqual(s.diff(s.log(x**2 + 5), x).subs(x, 2), s.Rational(4, 9))
        self.assertEqual(
            s.integrate((x - 1) * (x - 3), (x, 1, 3)) + 4, s.Rational(8, 3)
        )
        self.assertEqual(
            s.integrate(3 * x * (2 - x) / 4, (x, 0, s.Rational(1, 2))),
            s.Rational(5, 32),
        )
        self.assertEqual(s.discriminant(x**2 - 3 * x + 4 - m, x), 4 * m - 7)
        area = 4 * x - x**3 / 4
        optimum = s.solve(s.diff(area, x), x)[-1]
        self.assertEqual(s.simplify(area.subs(x, optimum) / optimum), s.Rational(8, 3))
        rate = 6 * x - x * x
        self.assertEqual(s.solve(rate - 5, x), [1, 5])
        for capacity in range(27, 32):
            peak = 18 + s.integrate(rate, (x, 0, 5)) - 5 * (5 - m)
            opening = s.solve(peak - capacity, m)[0]
            self.assertTrue(0 < opening < 1)
            self.assertEqual(
                18 + s.integrate(rate, (x, 0, 6)) - 5 * (6 - opening),
                capacity - s.Rational(7, 3),
            )

        def success(p):
            return sum(s.binomial(5, i) * p**i * (1 - p) ** (5 - i) for i in [4, 5])

        self.assertEqual(
            (7 * success(s.Rational(4, 5)) + 3 * success(s.Rational(3, 5))) / 10,
            s.Rational("0.617184"),
        )
        self.assertEqual(round(float(14 - 12 * s.cos(5 * s.pi / 8)), 2), 18.59)
        f = x * s.exp(-x)
        intercept = s.simplify(f - x * s.diff(f, x))
        self.assertEqual(s.solve(s.diff(intercept, x), x), [0, 2])
        self.assertEqual(s.limit(intercept, x, s.oo), 0)
        self.assertEqual(s.simplify(intercept.subs(x, 2) - 4 / s.E**2), 0)


class GlyphProposal(unittest.TestCase):
    def test_library_revocation_and_missing_render_page(self):
        sha = "a" * 64
        rid = sha[:12] + ":A:1"
        r = {
            "record_id": rid,
            "document": {"sha256": sha},
            "contract": "question-record/v1",
            "contract_minor": 2,
            "dataset": {"set": "dev"},
            "parser": {"commit": "pin"},
            "formulas": [],
        }
        g = {
            "schema": "glyph-evidence/v2",
            "paper_sha256": sha,
            "producer": {"engine": "TITAN"},
            "page": 2,
            "coord": "pdf-user-space-y-up",
            "drawing_key": {"cid": 2, "font_object": "test#1"},
            "render": {"dpi": 216, "dist": 0.13},
            "witness": {"library": "witness-lib@" + "b" * 64},
            "status": "char_identity_confirmed",
        }
        self.assertEqual(Dependencies([r]).review_glyph(g, []), "insufficient_evidence")
        g["render"]["page"] = 2
        d = Dependencies([r])
        d.bind("proof", {rid})
        self.assertEqual(d.review_glyph(g, []), "visual_review_only")
        self.assertEqual(
            d.review_glyph(
                g,
                [{"library_sha": "b" * 64, "reason": "fixture", "date": "2026-12-13"}],
            ),
            "revoked",
        )
        self.assertIn("proof", d.stale)
        self.assertEqual(d.review_glyph(g, []), "revoked")
        self.assertIn("proof", d.stale)
