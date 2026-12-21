from collections import Counter
from unittest import TestCase

from vce_pie.core import methods
from vce_pie.curriculum import research_graph


class ResearchCurriculumTests(TestCase):
    def test_frozen_locator_denominator(self):
        index = research_graph().source_index
        groups = index["groups"]
        counts = Counter()
        for label, rows in groups.items():
            counts[label.split(".")[0]] += len(rows)
        self.assertEqual(counts, {"U1": 82, "U2": 85, "U34": 117})
        self.assertEqual(len({p for rows in groups.values() for p, _ in rows}), 284)
        self.assertEqual({len(groups[f"{unit}.O{n}"]) for unit in counts for n in (1, 2, 3)}, {1})

    def test_skill_graph_and_legacy_graph(self):
        graph = research_graph()
        self.assertEqual(len(graph.skills), 67)
        self.assertEqual(len(graph.relationships), 133)
        self.assertEqual(len(methods().skills), 6)
        self.assertIn("power-rule", graph.requirements("chain-rule"))
        self.assertIn("independence", graph.requirements("binomial-event"))
        self.assertEqual({r[1] for r in graph.relationships},
                         {"prerequisite", "progression", "parallel", "transfer"})
