from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.examination import ExaminationBlueprint, assemble, examination_checks


class ExaminationTests(TestCase):
    def test_research_blueprint_fails_closed(self):
        require_mie(self)
        exam = assemble()
        self.assertEqual(exam.blueprint.total, 40)
        self.assertEqual(exam.blueprint.writing_minutes, 60)
        self.assertEqual(exam.status, "BLOCKED")
        self.assertTrue(all(passed for _, passed in exam.checks))
        self.assertEqual(examination_checks(exam.blueprint, exam.items), exam.checks)
        self.assertFalse(all(passed for _, passed in examination_checks(exam.blueprint, exam.items[:-1])))
        with self.assertRaisesRegex(ValueError, "BLOCKED"):
            assemble(ExaminationBlueprint(area_marks=(99, 8, 16, 8)))
