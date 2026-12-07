from collections import Counter
from unittest import TestCase

from test_student_copy import require_mie
from vce_pie.prometheus.cohorts import advanced_requests, ladder_requests
from vce_pie.prometheus.construction import construct
from vce_pie.prometheus.teaching import Claim, DiagnosticLedger, diagnose, equivalent, execute_errors, mark
from vce_pie.prometheus.verification import review


class PrometheusTeachingTests(TestCase):
    def test_error_execution_and_remediation(self):
        require_mie(self)
        mechanisms = set()
        for _,band,spec in ladder_requests():
            if band!=10:
                continue
            q=construct(spec)
            solution=review(q,q.text).solution
            correct={step.operation:step.value for step in solution.steps}
            paths=execute_errors(solution)
            self.assertTrue(paths)
            mechanisms.update(p.rule for p in paths)
            self.assertTrue(all(not equivalent(p.proposed,correct[p.operation]) for p in paths))
            sample=paths[0]
            matches,practice=diagnose(solution,{sample.operation:sample.proposed},50)
            self.assertIn(sample,matches)
            self.assertEqual(review(practice,practice.text).mathematics,"LOCALLY VERIFIED")
            empty,practice=diagnose(solution,correct,50)
            self.assertEqual(empty,())
            self.assertIsNone(practice)
            attempted={sample.operation:sample.proposed}
            ledger=DiagnosticLedger().record(solution,attempted).record(solution,attempted)
            self.assertTrue(all(count==1 for _,count,_ in ledger.hypotheses()))
        self.assertGreaterEqual(len(mechanisms),40)

    def test_200_stratified_typed_submissions(self):
        require_mie(self)
        import sympy as s
        outcomes=Counter()
        # Use six copies per theme, then four additional cases drawn across themes.
        cohort=list(advanced_requests())
        selected=[row for i,row in enumerate(cohort) if i%10<6 or (i%10==6 and i//10<4)]
        self.assertEqual(len(selected),40)
        for _,spec in selected:
            q=construct(spec)
            solution=review(q,q.text).solution
            correct={step.operation:Claim(step.value) for step in solution.steps}
            last=solution.steps[-1]
            typed=mark(solution,correct)
            self.assertEqual({d.status for d in typed},{"CREDIT"})
            outcomes["complete"]+=1
            alternate={key:Claim(s.expand(c.value)) if isinstance(c.value,s.Expr) else c
                       for key,c in correct.items()}
            self.assertEqual(mark(solution,alternate),typed)
            outcomes["equivalent"]+=1
            partial=dict(correct)
            partial.pop(last.operation)
            self.assertEqual(mark(solution,partial)[-1].status,"MISSING")
            outcomes["partial"]+=1
            invalid=correct|{last.operation:Claim(last.value,witness=s.Symbol("y"))}
            self.assertIn(mark(solution,invalid)[-1].status,{"INVALID_EVIDENCE","ABSTAINED"})
            outcomes["right_answer_unsupported_reason"]+=1
            self.assertTrue(all(p.status=="ABSTAINED" for p in mark(solution,"I found the answer by graphing.")))
            outcomes["free_text_abstained"]+=1
        self.assertEqual(sum(outcomes.values()),200)

    def test_invalid_reason_and_follow_through(self):
        require_mie(self)
        import sympy as s
        from vce_pie.prometheus.model import Request
        from vce_pie.prometheus.solve import normal_model
        q=construct(Request(("integral","balance"),17))
        solution=review(q,q.text).solution
        x=s.Symbol("x",real=True)
        f,domain=normal_model(solution.problem)
        correct={step.operation:Claim(step.value) for step in solution.steps}
        value=correct["integral"].value
        alternative=correct|{"integral":Claim(value,s.integrate(f,x)+4)}
        self.assertEqual(mark(solution,alternative)[-1].status,"CREDIT")
        false_reason=correct|{"integral":Claim(value,x)}
        self.assertEqual(mark(solution,false_reason)[1].status,"INVALID_EVIDENCE")
        self.assertEqual(mark(solution,false_reason)[-1].status,"DEPENDENCY_MISSING")
        wrong=value+1
        carried=correct|{"integral":Claim(wrong),"balance":Claim(-wrong/(domain.end-domain.start))}
        self.assertEqual(mark(solution,carried)[-1].status,"FOLLOW_THROUGH")
