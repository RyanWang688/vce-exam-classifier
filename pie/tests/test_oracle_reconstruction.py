from types import SimpleNamespace
from unittest import TestCase

from vce_pie.oracle.reconstruction import coverage, information_frame, mode, NUMBER


class OracleReconstructionTests(TestCase):
    def test_exam_types_do_not_mix(self):
        self.assertEqual(mode(SimpleNamespace(exam="1"),{"section":"Section B"}),"Exam 1")
        exam2=SimpleNamespace(exam="2")
        self.assertEqual(mode(exam2,{"section":"Section B","question_type":"extended response"}),"Exam 2 / B")
        self.assertEqual(mode(exam2,{"section":None,"question_type":"multiple choice","marks":1}),"Exam 2 / A")
        self.assertEqual(mode(exam2,{"section":None,"question_type":"unknown","marks":1}),"Exam 2 / section unresolved")

    def test_visible_response_structure_is_separate_from_semantics(self):
        native="Question 3\nThe outcome is\nA. 1\nB. 2\nC. 4\nD. 5"
        contract,features,answer=information_frame(native,"Exam 2 / A",{},0)
        self.assertEqual(contract,"select among visible alternatives")
        self.assertIn("choice representations",features)
        self.assertEqual(answer,"choose a numeric, interval, or set candidate")
        self.assertEqual(information_frame(native,"Exam 2 / B",{},0)[0],"provide a written mathematical response")
        self.assertEqual(coverage("12 12 3","12 3",NUMBER),2/3)
