from fractions import Fraction
from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.oracle.visual import FLOW, SCENE, certify_flow, displayed_table, graph_svg, recover_graph, solve_flow, solve_shift


class OracleVisualTests(TestCase):
    def test_chart_recovers_visible_coordinates_and_abstains_when_removed(self):
        require_mie(self)
        svg=graph_svg(SCENE)
        self.assertEqual(recover_graph(svg),SCENE.points)
        outcome=certify_flow(SCENE,svg,FLOW.initial)
        self.assertEqual(outcome["peak_times"],(Fraction(17,4),))
        self.assertEqual(outcome["peak"],Fraction(147,4))
        self.assertEqual(outcome["final"],24)
        self.assertGreaterEqual(outcome["minimum"],10)
        with self.assertRaisesRegex(ValueError,"supplies required"):
            solve_flow("",FLOW.initial)
        changed=svg.replace('text-anchor="middle">5</text>','text-anchor="middle">6</text>',1)
        with self.assertRaisesRegex(ValueError,"ticks|scale"):
            recover_graph(changed)

    def test_table_ablation_and_direction_of_conditioning(self):
        outcome=solve_shift(displayed_table(),90)
        self.assertEqual(outcome["night_given_delayed"],Fraction(3,5))
        self.assertEqual(outcome["delayed_given_night"],Fraction(3,10))
        self.assertEqual(outcome["break_even_fee"],27)
        with self.assertRaisesRegex(ValueError,"supplies required"):
            solve_shift("",90)
