from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.prometheus.publication import build, document


class PrometheusPublicationTests(TestCase):
    def test_checked_mathematical_projection_and_edition_separation(self):
        require_mie(self)
        items,checks=build(20261207)
        student=document(items)
        teacher=document(items,teacher=True)
        self.assertTrue(all(checks.values()))
        self.assertEqual(len(items),8)
        self.assertEqual(sum(sum(marks) for *_,marks in items),40)
        self.assertIn("cases(",student)
        self.assertNotIn("Admissible solutions",student)
        self.assertNotIn("[Method]",student)
        self.assertIn("Admissible solutions",teacher)
        self.assertIn("[Method]",teacher)
        self.assertNotIn("**",student)
