"""Publish the first technology-free Prometheus research paper in Typst."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from .construction import construct
from .model import Request
from .verification import review

BLUEPRINT = (
    ("Algebra", ("roots",), 3, 4),
    ("Calculus", ("tangent",), 3, 4),
    ("Functions", ("logarithm","domain","derivative"), 3, 4),
    ("Probability", ("probability",), 3, 5),
    ("Functions", ("compose","domain","parameter"), 9, 14),
    ("Calculus", ("compose","area","balance"), 9, 14),
    ("Probability", ("density","conditional","variance"), 6, 9),
    ("Calculus", ("piecewise","integral"), 4, 6),
)


def math(value):
    import sympy as s

    if isinstance(value, tuple):
        return "(" + ", ".join(map(math,value)) + ")"
    if value == s.S.EmptySet:
        return "emptyset"
    if value in (s.oo,-s.oo):
        return "infinity" if value==s.oo else "-infinity"
    if isinstance(value,s.Interval):
        return ("(" if value.left_open else "[") + math(value.start) + ", " + math(value.end) + (
            ")" if value.right_open else "]"
        )
    if isinstance(value,s.Union):
        return " union ".join(map(math,value.args))
    if isinstance(value,s.FiniteSet):
        return '"{" ' + ", ".join(map(math,sorted(value))) + ' "}"'
    if isinstance(value,(s.Symbol,int,s.Integer)):
        return str(value)
    if isinstance(value,s.Rational):
        return ("-" if value < 0 else "") + f"frac({abs(value.p)}, {value.q})"
    if isinstance(value,s.Add):
        terms=value.as_ordered_terms()
        out=math(terms[0])
        for term in terms[1:]:
            out += (" - "+math(-term)) if term.could_extract_minus_sign() else (" + "+math(term))
        return out
    if isinstance(value,s.Mul):
        coefficient,factors=value.as_coeff_Mul()
        prefix="-" if coefficient == -1 else "" if coefficient == 1 else math(coefficient)+" "
        return prefix+" ".join("("+math(a)+")" if a.is_Add else math(a) for a in factors.as_ordered_factors())
    if isinstance(value,s.Pow):
        base,exponent=value.args
        if exponent == -1:
            return f"frac(1, {math(base)})"
        return ("("+math(base)+")" if base.is_Add or base.is_Mul else math(base))+"^("+math(exponent)+")"
    if getattr(value,"func",None) == s.log:
        return "ln("+math(value.args[0])+")"
    raise ValueError(f"Unsupported displayed mathematical value: {type(value).__name__}.")


def formula(text):
    return "$"+text+"$"


def plain(text):
    return "#text(" + json.dumps(text,ensure_ascii=False) + ")"


TASKS = {
    "piecewise": "Find the value at the join and justify continuity there.",
    "compose": "Expand the rule for $h(x)$.",
    "domain": "Determine the admissible domain.",
    "roots": "Find all zeros in the admissible domain.",
    "sign": "Identify the intervals on which the function is positive or negative.",
    "derivative": "Differentiate the function with respect to $x$.",
    "tangent": "Determine the equation of the tangent at the stated input.",
    "stationary": "Find all stationary inputs strictly inside the domain.",
    "extrema": "Find the absolute minimum and maximum, checking stationary inputs and endpoints.",
    "range": "State the exact range.",
    "parameter": "For each real $k$, classify the number of admissible solutions of $h(x) = k$.",
    "partition": "Find the signed integral on each interval formed by the endpoints and zeros.",
    "integral": "Evaluate the signed integral over the entire admissible domain.",
    "area": "Find the geometric area between the graph and the horizontal axis.",
    "balance": "Find $c$ so that translating the graph by $c$ vertically gives signed integral zero.",
    "weights": "Construct an exact probability mass table for $X$.",
    "probability": "Find the probability of the target event.",
    "conditional": "Find the probability of the target event given the stated condition.",
    "variance": "Find the variance of $X$.",
    "logarithm": "Rewrite $f(x)$ as a single natural logarithm plus a constant.",
    "density": "Find the normalising constant $c$.",
}


def model_lines(model):
    if t := model.trial:
        return [f"Let $X$ count successes in {t.count} independent trials, each with success probability "
                +formula(math(t.chance))+".",
                f"The target event is $X >= {t.event}$. The condition is $X >= {t.given}$."]
    if d := model.density:
        return [f"$X$ has density $c x$ on $[0, {math(d.upper)}]$ and zero elsewhere.",
                f"The target event is $X >= {math(d.event)}$. The condition is $X >= {math(d.given)}$."]
    if model.right_branch:
        left,right=model.outer,model.right_branch
        return ["Let " + formula(
            f'f(x) = cases({math(left.expression)} & "for" {math(left.bounds[0])} <= x <= {math(left.bounds[1])}, '
            f'{math(right.expression)} & "for" {math(right.bounds[0])} <= x <= {math(right.bounds[1])})'
        ) + "."]
    rows = [f"Let "+formula(f"{name}(x) = {math(rule.expression)}")+
            f" for $x in [{math(rule.bounds[0])}, {math(rule.bounds[1])}]$."
            for name, rule in (("f",model.outer),("g",model.inner)) if rule]
    if model.inner:
        rows.append("Define $h = f compose g$.")
    if model.tangent_at is not None:
        rows.append(f"The contact input is $x = {math(model.tangent_at)}$.")
    return rows


def answers(step):
    if step.operation == "parameter":
        rows = "\n".join("["+formula(math(region))+f"], [{count}]," for region,count in step.value)
        return "#table(columns: (1fr, 1fr), [*Values of k*], [*Admissible solutions*],\n"+rows+")"
    if step.operation == "weights":
        rows = ", ".join(f"[{i}], ["+formula(math(v)) + "]" for i,v in step.value)
        return "#table(columns: (1fr, 1fr), [*Count*], [*Probability*], "+rows+")"
    if step.operation == "sign":
        positive,negative=map(lambda v:formula(math(v)), step.value)
        return f"Positive on {positive} and negative on {negative}."
    return formula(math(step.value))


NOTATION_METHODS = {
    "balance": "An additive shift contributes the shift multiplied by the interval length. Set that contribution plus the signed integral equal to zero and solve for the shift.",
    "extrema": "Evaluate the function at each stationary input and at both endpoints. Compare the resulting values.",
    "parameter": "Split at the vertex. Count one solution per monotone branch reaching the level; count a shared vertex only once. Alternatively solve the quadratic level equation and restrict its solutions to the stated domain.",
    "partition": "Split at every zero in the domain. Evaluate the antiderivative at consecutive boundaries.",
    "integral": "Find a polynomial antiderivative. Subtract the value at the lower endpoint from its value at the upper endpoint.",
    "area": "Add the magnitudes of the separate signed integrals.",
    "density": "Integrate the density over its support. Set the integral to one and solve for c.",
    "variance": "Calculate the second moment and subtract the squared mean. This equals the integral of the squared deviation weighted by the density.",
    "tangent": "Evaluate the derivative at the contact input. Substitute the contact point and slope into point-slope form.",
}


def build(seed):
    items=[]
    for i,(area,goals,marks,minutes) in enumerate(BLUEPRINT):
        q=construct(Request(goals,seed+33*i))
        verdict=review(q,q.text)
        if verdict.semantics!="EQUIVALENT" or verdict.mathematics!="LOCALLY VERIFIED":
            raise ValueError(f"Exam item {i+1} is blocked: {verdict.reason}")
        minimum=len(verdict.solution.steps)
        if minimum>marks:
            raise ValueError("Mark budget is smaller than the number of evidence steps.")
        points=[1]*minimum
        for j in range(marks-minimum):
            points[-1-j%minimum] += 1
        items.append((area,minutes,q,verdict.solution,points))
    checks={
        "marks":sum(sum(marks) for *_,marks in items)==40,
        "time":sum(minutes for _,minutes,*_ in items)==60,
        "four_areas":len({area for area,*_ in items})==4,
        "multipart_dependency":any(q.problem.graph.depth>=5 for _,_,q,_,_ in items),
        "no_exact_repeats":len({q.digest for _,_,q,_,_ in items})==len(items),
        "signatures_distinct":len({q.problem.graph.operations for _,_,q,_,_ in items})==len(items),
        "all_locally_verified":len(items)==len(BLUEPRINT),
    }
    if not all(checks.values()):
        raise ValueError("Exam constraints are inconsistent.")
    return items,checks


STYLE = """
#set page(paper: "a4", margin: (x: 21mm, top: 18mm, bottom: 18mm), numbering: "1",
  header: align(right, text(size: 8pt, fill: rgb("#40536a"))[ATHENA  /  PROMETHEUS]))
#set text(font: "Libertinus Serif", size: 10pt, fill: rgb("#17283a"))
#set par(leading: 0.65em)
#set heading(numbering: none)
#show heading.where(level: 1): set text(size: 17pt, weight: "bold", fill: rgb("#123654"))
#show heading.where(level: 2): set text(size: 11pt, weight: "bold", fill: rgb("#123654"))
#let answer-lines(n) = { for i in range(n) { v(7mm); line(length: 100%, stroke: (paint: rgb("#d0d9e1"), thickness: 0.5pt)) } }
"""


def document(items,teacher=False):
    view="Teacher" if teacher else "Student"
    rows = [
        STYLE,
        '#set par(spacing: 0.50em, leading: 0.50em)' if teacher else '',
        "= Mathematical Methods",
        f"#text(size: 16pt)[Prometheus research paper · {view} edition]",
        "#v(3mm)",
        "#table(columns: (1fr, 1fr, 1fr), fill: rgb(\"#eaf1f6\"), "
        "[*Reading*\n15 minutes], [*Writing*\n60 minutes], [*Total*\n40 marks])",
        "Original research prototype. External approval pending.",
        "Technology-free practice. Answer every part. Show exact working. Identify any earlier result you use.",
        "#v(3mm)",
    ]
    for number,(_,_,q,solution,marks) in enumerate(items,1):
        if number in (2,3,5,6,7,8):
            rows.append("#pagebreak()")
        rows.append(f"= Question {number} #h(1fr) {sum(marks)} marks")
        rows.extend(model_lines(q.problem.model))
        for i,(step,points) in enumerate(zip(solution.steps,marks)):
            if not teacher and number in (5,6) and i==4:
                rows += ["#pagebreak()", f"= Question {number} (continued)"]
            label=chr(97+i)
            using=" Use "+", ".join(f"({chr(97+j)})" for j in step.parents)+"." if step.parents else ""
            rows.append(f"== ({label}) #h(1fr) {points} {'mark' if points==1 else 'marks'}")
            rows.append(TASKS[step.operation]+using)
            if teacher:
                rows.append("#text(weight: \"bold\")[Method] "+
                            plain(step.argument if q.problem.model.form == "piecewise" else NOTATION_METHODS.get(step.operation,step.argument)))
                rows.append(answers(step))
                award = ("1 mark for the complete mathematical result." if points==1
                         else f"{points-1} method {'mark' if points==2 else 'marks'} for justified reasoning and "
                              "1 accuracy mark for the complete result.")
                rows.append("#text(size: 9pt, fill: rgb(\"#40536a\"))[" + plain(award) + "]")
            else:
                rows.append(f"#answer-lines({2 if points==1 else 3})")
    if teacher:
        rows.extend(("#pagebreak()", "= Blueprint and review status",
                     "Study Design 2023–2027. Exam 1 structure uses the March 2025 examination specifications.",
                     "The writing-time estimates and the ability to distinguish levels of student attainment await teacher evaluation. "
                     "External approval is pending. Use this paper for research review only."))
        totals=Counter()
        for i,(area,minutes,_,solution,marks) in enumerate(items,1):
            totals[area]+=sum(marks)
            rows.append(plain(f"Q{i} · {area} · {sum(marks)} marks · {minutes} min · dependency depth "
                              f"{solution.problem.graph.depth}."))
        rows.append(plain("Mark distribution · "+", ".join(f"{k} {v}" for k,v in totals.items())+"."))
    return "\n\n".join(rows)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--runtime",type=Path)
    args=parser.parse_args()
    if args.runtime:
        sys.path.append(str(args.runtime))
    import typst

    items,checks=build(20261207)
    args.output.mkdir(parents=True,exist_ok=True)
    for view in ("student","teacher"):
        typst.compile(document(items,view=="teacher").encode("utf-8"),
                      output=args.output/f"PROMETHEUS-exam-{view}.pdf", timestamp=0)
    print(json.dumps(checks,indent=2))


if __name__=="__main__":
    main()
