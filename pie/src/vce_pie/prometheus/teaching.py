"""Exact wrong-path execution and evidence-dependent research marking."""

from dataclasses import dataclass
from fractions import Fraction

from .construction import construct
from .model import Request
from .solve import normal_model


def equivalent(a, b):
    import sympy as s

    if isinstance(a, tuple) or isinstance(b, tuple):
        return isinstance(a, tuple) and isinstance(b, tuple) and len(a) == len(b) and all(
            equivalent(v, w) for v,w in zip(a,b)
        )
    if isinstance(a, s.Set) or isinstance(b, s.Set):
        return isinstance(a, s.Set) and isinstance(b, s.Set) and a.symmetric_difference(b) == s.S.EmptySet
    if not isinstance(a, (int, Fraction, s.Expr)) or not isinstance(b, (int, Fraction, s.Expr)):
        return False
    return s.expand(a-b) == 0


@dataclass(frozen=True)
class WrongPath:
    rule: str
    operation: str
    proposed: object
    mistake: str
    correction: str


def execute_errors(solution):
    import sympy as s

    data = {step.operation: step.value for step in solution.steps}
    model = solution.problem.model
    paths = []

    def case(op, rule, wrong, mistake, correction):
        if op in data and not equivalent(wrong, data[op]):
            paths.append(WrongPath(rule, op, wrong, mistake, correction))

    if model.density or model.logarithmic or model.form != "polynomial":
        return ()
    if model.trial:
        t = model.trial
        n,p,k,b = t.count,t.chance,t.event,t.given
        from math import comb

        weights = tuple(comb(n,j)*p**j*(1-p)**(n-j) for j in range(n+1))
        event, given = sum(weights[k:]), sum(weights[b:])
        case("probability","point-only",weights[k],"Use the first mass only.","Add every mass at or above the bound.")
        case("probability","strict-tail",sum(weights[k+1:]),"Exclude equality at the threshold.","Include the stated threshold.")
        case("probability","opposite-tail",sum(weights[:k]),"Calculate the complementary tail.","Read the inequality direction.")
        case("probability","omit-combination-factor",sum(p**j*(1-p)**(n-j) for j in range(k,n+1)),
             "Use one ordering per count.","Multiply by the number of orderings for each count.")
        case("conditional","unscaled-intersection",event,"Use the joint mass without normalization.","Divide by the given event's mass.")
        case("conditional","reverse-conditioning",s.S.One,"Use target as the condition.","Write the denominator before evaluating.")
        case("conditional","assume-event-independence",given,"Substitute the given event's marginal mass.",
             "These nested events are dependent; use the intersection.")
        case("conditional","conditional-complement",1-event/given,"Find the opposite event under the condition.",
             "Translate the conditional inequality before taking complements.")
        case("variance","uncentred-moment",sum(j*j*w for j,w in enumerate(weights)),"Use the second raw moment.",
             "Subtract the squared mean.")
        case("variance","variance-is-mean",n*p,"Report the mean as variance.","Use np(1−p) rather than np.")
        case("variance","square-success-chance",n*p*p,"Use p for both success and failure.","Use 1−p for failure.")
        case("variance","sd-for-variance",s.sqrt(n*p*(1-p)),"Apply an extra square root.","Report variance in squared units.")
        case("conditional-variance","ignore-variance-conditioning",n*p*(1-p),"Use the unconditioned variance.",
             "Discard infeasible outcomes and renormalize their remaining weights.")
        case("conditional-variance","conditional-first-moment",
             sum(j*weights[j] for j in range(b,n+1))/given,"Report the conditional mean.",
             "Find squared deviations about the conditional mean.")
        threshold = data.get("threshold")
        if threshold is not None:
            case("threshold","offbyone-risk-threshold",threshold-1,"Stop before checking the risk ceiling.",
                 "Check both the selected tail and the preceding tail.")
            case("threshold","maximum-vs-minimum-threshold",n+1,"Use any acceptable count.",
                 "Choose the smallest count that meets the ceiling.")
        return tuple(paths)

    x = s.Symbol("x", real=True)
    f, domain = normal_model(solution.problem)
    a,b=domain.start,domain.end
    p = s.Poly(f,x)
    slope=s.diff(f,x)
    integral=s.integrate(f,(x,a,b))
    left,right=f.subs(x,a),f.subs(x,b)
    roots=data.get("roots")
    if roots:
        case("roots","root-sign",s.FiniteSet(*(-v for v in roots)),"Use the factor constant as its root.","Solve each factor equation.")
        case("roots","single-root",s.FiniteSet(max(roots)),"Keep only the larger root.","Solve both branches and filter by domain.")
        case("roots","boundary-as-zero",roots.union(s.FiniteSet(a,b)),"Treat domain endpoints as zeros.","Evaluate the function at boundaries.")
    if model.inner and "domain" in data:
        case("domain","inner-domain-only",s.Interval(*model.inner.bounds),"Apply only the inner domain.",
             "Take the inverse image of the outer interval and intersect.")
        case("domain","outer-domain-as-input",s.Interval(*model.outer.bounds),"Copy the outer domain to x.",
             "The outer interval constrains g(x), not x.")
        if s.diff(model.inner.expression,x)<0:
            case("domain","lost-negative-affine-direction",s.S.EmptySet,"Keep the endpoint order under a decreasing affine map.",
                 "Reverse the inequality or sort its inverse endpoints.")
        case("compose","reverse-composition",s.expand(model.inner.expression.subs(x,model.outer.expression)),
             "Apply the outer rule first.","Evaluate g before applying f.")
        case("compose","multiply-functions",s.expand(model.inner.expression*model.outer.expression),
             "Multiply the two rules.","Substitute the whole inner expression for each x in f.")
        case("compose","omit-cross-product",s.expand(f-p.nth(1)*x),
             "Drop the linear cross term when expanding a shifted square.","Expand both factors and collect like terms.")
    case("derivative","unchanged-power",s.expand(slope*x),"Retain the exponent upon differentiation.",
         "Reduce each positive power by one.")
    case("derivative","retain-constant",slope+p.nth(0),"Keep the constant term.","A constant differentiates to zero.")
    case("derivative","leading-term-only",2*p.nth(2)*x,"Differentiate only the quadratic term.","Apply the rule to every term.")
    case("derivative","forget-leading-power",p.nth(2)*x+p.nth(1),"Reduce the power without multiplying by it.",
         "Multiply each coefficient by the original power.")
    case("stationary","zero-function-instead",s.solveset(f,x,domain=domain),"Set the function itself to zero.",
         "Solve f′(x)=0, using the interior domain.")
    cp=s.solve(slope,x)
    if cp:
        vertex=cp[0]
        value=f.subs(x,vertex)
        case("stationary","stationary-output-as-input",s.FiniteSet(value),"Report the stationary output as an input.",
             "Give the x-coordinate solving f′(x)=0.")
        case("extrema","vertex-only",(value,value),"Use the vertex for both extrema.","Also evaluate both endpoints.")
        case("extrema","endpoints-only",(min(left,right),max(left,right)),"Compare endpoints and skip the vertex.",
             "Check every interior stationary point.")
    if "extrema" in data:
        case("extrema","reverse-extrema",data["extrema"][::-1],"Swap the least and greatest values.",
             "Order the candidate values and identify each extreme.")
    case("range","domain-for-range",domain,"Report the input interval as the range.",
         "Report the attained outputs between the absolute extrema.")
    if "tangent" in data:
        u=model.tangent_at
        case("tangent","height-as-intercept",s.expand(slope.subs(x,u)*x+f.subs(x,u)),
             "Take the contact height as the y-intercept.","Compute the intercept from the actual point and slope.")
        case("tangent","secant-as-tangent",s.expand(f.subs(x,u)+(right-left)/(b-a)*(x-u)),
             "Use the domain-wide average rate.","Use the derivative at the contact point.")
    case("integral","reverse-bounds",-integral,"Subtract the upper evaluation from the lower.",
         "Use F(upper) − F(lower).")
    case("integral","endpoint-trapezoid",(b-a)*(left+right)/2,
         "Treat the chord trapezoid as exact.","Use a verified polynomial antiderivative.")
    case("integral","omit-lower-value",s.integrate(f,x).subs(x,b),"Keep the upper antiderivative value only.",
         "Subtract the lower evaluation.")
    case("area","signed-for-area",integral,"Allow negative portions to cancel.","Sum magnitudes on each sign region.")
    if "partition" in data:
        case("area","drop-negative-region",sum(v for v in data["partition"] if v>0),
             "Count only regions above the axis.","Add the reflected magnitude of each region below it.")
        case("area","double-reflect",sum(abs(v) for v in data["partition"]) + sum(-v for v in data["partition"] if v<0),
             "Add the negative region twice after reflecting it.","Count each interval once.")
    case("balance","omit-interval-length",-integral,"Subtract the integral itself as a constant.",
         "Divide by the interval length to obtain the constant adjustment.")
    case("balance","move-wrong-sign",integral/(b-a),"Move the signed integral without changing its sign.",
         "Solve integral(f) + c(b−a)=0 for c.")
    if "parameter" in data:
        rows=data["parameter"]
        case("parameter","ignore-repeated-root-boundary",tuple((r,2 if i==1 else n) for i,(r,n) in enumerate(rows)),
             "Count both quadratic branches at their shared vertex.","Count the shared vertex once.")
        case("parameter","ignore-domain-branch-end",tuple((r,n if i<3 else 2) for i,(r,n) in enumerate(rows)),
             "Allow both quadratic branches at every height above the minimum.",
             "Check where each branch meets a domain endpoint.")
    return tuple(paths)


def diagnose(solution, claims, seed):
    """Return all matching explanations. Exact answers alone do not imply mastery."""
    matches=tuple(path for path in execute_errors(solution)
                  if path.operation in claims and equivalent(path.proposed,claims[path.operation]))
    if not matches:
        return (), None
    operation=matches[0].operation
    goals=("compose","domain") if operation=="domain" and solution.problem.model.inner else (operation,)
    practice=construct(Request(goals, seed))
    return matches, practice


@dataclass(frozen=True)
class Claim:
    value: object
    witness: object = None


@dataclass(frozen=True)
class Credit:
    operation: str
    status: str


def mark(solution, claims):
    """Accept typed claims; unsupported free writing abstains."""
    import sympy as s

    if not isinstance(claims,dict) or any(not isinstance(v,Claim) for v in claims.values()):
        return tuple(Credit(step.operation,"ABSTAINED") for step in solution.steps)
    x=s.Symbol("x",real=True)
    credit=[]
    for step in solution.steps:
        claim=claims.get(step.operation)
        if claim is None:
            status="MISSING"
        elif claim.witness is not None:
            if step.operation=="integral":
                f,_=normal_model(solution.problem)
                valid=isinstance(claim.witness,s.Expr) and equivalent(s.diff(claim.witness,x),f)
                status="CREDIT" if valid and equivalent(claim.value,step.value) else "INVALID_EVIDENCE"
            elif step.operation=="tangent":
                f,_=normal_model(solution.problem)
                p=solution.problem.model.tangent_at
                valid=isinstance(claim.witness,s.Expr) and equivalent(s.rem(f-claim.witness,(x-p)**2,x),0)
                status="CREDIT" if valid and equivalent(claim.witness,claim.value) and equivalent(claim.value,step.value) else "INVALID_EVIDENCE"
            else:
                status="ABSTAINED"
        else:
            status="CREDIT" if equivalent(claim.value,step.value) else "INCORRECT"
        if status=="CREDIT" and any(credit[i].status!="CREDIT" for i in step.parents):
            status="DEPENDENCY_MISSING"
        if step.operation=="balance" and status in {"INCORRECT","DEPENDENCY_MISSING"} and claim:
            integral=claims.get("integral")
            if integral and isinstance(integral.value,(s.Rational,Fraction,int)) and integral.witness is None:
                _,domain=normal_model(solution.problem)
                if equivalent(claim.value,-integral.value/(domain.end-domain.start)):
                    status="FOLLOW_THROUGH"
        credit.append(Credit(step.operation,status))
    return tuple(credit)

@dataclass(frozen=True)
class DiagnosticLedger:
    # A semantic problem identity prevents paraphrases or retries from inflating evidence.
    attempts: tuple[tuple[object, tuple[str, ...]], ...] = ()

    def record(self, solution, attempted):
        candidates = tuple(sorted({p.rule for p in execute_errors(solution)
                                   if p.operation in attempted
                                   and equivalent(p.proposed,attempted[p.operation])}))
        past = tuple(row for row in self.attempts if row[0] != solution.problem)
        return DiagnosticLedger((*past,(solution.problem,candidates)))

    def hypotheses(self):
        from collections import Counter

        counts = Counter(rule for _,candidates in self.attempts for rule in candidates)
        return tuple((rule,count,"possible" if count==1 else "recurring; still uncertain")
                     for rule,count in sorted(counts.items()))
