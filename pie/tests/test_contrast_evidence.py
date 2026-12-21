import unittest

from vce_pie.oracle.assessment_author import Budget, generate
from vce_pie.oracle.contrast import make, signature, teach
from vce_pie.oracle.factor_evidence import Register, complete, infer
from vce_pie.oracle.logos import Rules


def example():
    return Rules(
        (("sin", ("cos", 1)), ("cos", ("sin", -1))), (("u", "v", 1), ("v", "u", 1))
    )


class Teaching(unittest.TestCase):
    def test_curve_identity(self):
        from vce_pie.oracle.singularity_book import curve_key

        k = (-1, 0, -1, 0, 1, 0, -3)
        self.assertEqual(curve_key(k), curve_key(tuple(-3 * v for v in k[::-1])))
        self.assertNotEqual(curve_key(k), curve_key((-1, 0, -1, 0, 1, 0, 3)))

    def test_rank_and_revoke(self):
        data = [[i * j for j in range(4)] for i in range(4)]
        law = complete(data[:2], data[:2], (0, 1), (0, 1))
        registry = Register()
        with self.assertRaises(ValueError):
            registry.admit(data, law, "example", purpose="evaluation")
        key = registry.admit(data, law, "example", purpose="research-author")
        self.assertEqual(registry.read(key, 3, 3), 9)
        with self.assertRaises(ValueError):
            registry.read(key, -1, 0)
        registry.revoke(key)
        with self.assertRaises(KeyError):
            registry.read(key, 3, 3)
        with self.assertRaises(ValueError):
            registry.admit(data, law, "example", purpose="research-author")
        data[3][3] = 8
        with self.assertRaises(ValueError):
            registry.admit(data, law, "new", purpose="research-author")
        with self.assertRaises(ValueError):
            infer(data, 1)

    def test_equivalent_methods(self):
        obs = [(2, 2, 2, 2), (1, 1, 2, 1), (3, 3, 3, 0)]
        q = teach([(0, 0), (1, 0), (0, 1)], obs, 0)
        self.assertEqual(q.methods, (0, 2, 3))
        self.assertEqual(len(q.indices), 3)
        self.assertEqual(
            signature(q.signatures),
            signature(
                [tuple(row[i] for i in (0, 2, 1)) for row in reversed(q.signatures)]
            ),
        )
        with self.assertRaises(ValueError):
            teach([(0, 0), (1, 0)], obs[:2], 0)

    def test_paper(self):
        for seed, marks, topic in [(10, 40, "gradient"), (11, 30, "conditional")]:
            q, trace = make(topic, example(), seed)
            books, info = generate(Budget(marks, 2, seed, False), topic, example())
            self.assertEqual(sum(z for _, _, z in info["provenance"]), marks)
            self.assertIn(("reasoning", "contrast", q.total), info["provenance"])
            self.assertIn(q.stem, books["student"][0])
            self.assertEqual(len(set(zip(*trace["visible"]))), len(trace["methods"]))

    def test_unavailable(self):
        with self.assertRaises(ValueError):
            generate(Budget(40, 2, 1, False), "none", example())
        with self.assertRaises(ValueError):
            make("gradient", None, 0)
