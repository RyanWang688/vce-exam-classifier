"""Local exact certificates for three bounded additional mathematical object forms."""

from .model import OutsideScope
from .solve import Inference, Solution


def solve_extended(problem):
    import sympy as s

    model=problem.model
    x=s.Symbol("x",real=True)
    f=model.outer.expression
    lo,hi=model.outer.bounds
    domain=s.Interval(lo,hi)
    d=s.diff(f,x)
    entries={}
    if model.form=="trigonometry":
        a=f.coeff(s.cos(x))
        b=f.subs(x,s.pi)+a
        if not a>0 or (lo,hi)!=(-s.pi,s.pi):
            raise OutsideScope("The cosine certificate is limited to one centred period with positive amplitude.")
        lower,upper=b-a,b+a
        roots_level=-b/a
        if roots_level < -1 or roots_level > 1:
            roots=s.S.EmptySet
        else:
            angle=s.acos(roots_level)
            roots=s.FiniteSet(-angle,angle)
            if not all(domain.contains(root) and s.trigsimp(f.subs(x,root))==0 for root in roots):
                raise OutsideScope("Cosine inverse does not certify each root.")
        counts=(
            (s.Interval.open(-s.oo,lower),0),(s.FiniteSet(lower),2),
            (s.Interval.open(lower,upper),2),(s.FiniteSet(upper),1),(s.Interval.open(upper,s.oo),0),
        )
        entries={
            "trigonometry":((a,2*s.pi),"Read the amplitude and standard cosine period.",
                            "The range width is twice the amplitude and a full cosine cycle is 2π."),
            "roots":(roots,"Isolate cos(x), take inverse cosine, and check the reflected angle and endpoints.",
                     "Use the monotone half-periods, then substitute each listed angle."),
            "derivative":(d,"Differentiate cosine. The constant offset vanishes.","Compare with −A sin(x)."),
            "stationary":(s.FiniteSet(0),"Solve sin(x)=0 strictly inside the specified interval.",
                          "Both boundary angles are excluded from the stationary-input list."),
            "extrema":((lower,upper),"Evaluate at the left endpoint, centre and right endpoint.",
                       "Cosine is monotone on each side of zero within one centred period."),
            "range":(s.Interval(lower,upper),"Use the attained extreme values and continuity.",
                     "A positive affine transform of cosine maps [−1,1] to the calculated range."),
            "parameter":(counts,"Count solutions on the two monotone half-periods. Both outer endpoints attain the minimum; only the centre attains the maximum.",
                         "The inverse cosine produces opposite angles. They coincide only when the angle is zero; at π both endpoints remain admissible."),
        }
    elif model.form=="piecewise":
        g=model.right_branch.expression
        end=model.right_branch.bounds[1]
        if model.right_branch.bounds[0]!=hi or f.subs(x,hi)!=g.subs(x,hi):
            raise OutsideScope("The branch conditions do not define one value at the common join.")
        join=f.subs(x,hi)
        slope_g=s.diff(g,x)
        if d<=0 or slope_g>=0:
            raise OutsideScope("The piecewise certificate currently requires a tent with opposite nonzero slopes.")
        values=(f.subs(x,lo),join,g.subs(x,end))
        first=s.integrate(f,(x,lo,hi))
        second=s.integrate(g,(x,hi,end))
        if (first,second)!=((hi-lo)*(values[0]+join)/2,(end-hi)*(join+values[2])/2):
            raise OutsideScope("The affine antiderivative and signed trapezoid certificates disagree.")
        domain=s.Interval(lo,end)
        entries={
            "piecewise":(join,"Substitute the join input into both rules.",
                         "The two values agree and each affine branch is continuous up to the join."),
            "derivative":((d,slope_g),"Differentiate the two rules separately. The derivative does not exist at the join.",
                          "The left and right slopes have opposite signs."),
            "stationary":(s.S.EmptySet,"Neither branch derivative is zero. The join is not differentiable.",
                          "A corner can be an extremum without being a stationary point."),
            "extrema":((min(values),max(values)),"Evaluate at both endpoints and the corner.",
                       "On each affine interval the extrema occur at its endpoints."),
            "range":(s.Interval(min(values),max(values)),"Use the common join value and both outer endpoints.",
                     "The shared join fills the interval between the extreme outputs."),
            "integral":(first+second,f"Integrate the two rules separately at the join: contributions {first} and {second}.",
                        "Check both signed integrals with the affine trapezoid identity."),
        }
    elif model.form=="exponential":
        a=f.coeff(s.exp(x))
        if not a>0:
            raise OutsideScope("The exponential certificate requires positive amplitude.")
        h=s.limit(f,x,-s.oo)
        low,high=f.subs(x,lo),f.subs(x,hi)
        integral=s.integrate(f,(x,lo,hi))
        if integral!=s.expand(high-low+h*(hi-lo)):
            raise OutsideScope("The exponential integral certificates disagree.")
        entries={
            "exponential":(h,"Take the limit as x tends to negative infinity for the unrestricted rule.",
                           "The positive exponential factor tends to zero, leaving the constant offset."),
            "derivative":(d,"Differentiate the exponential term, dropping the constant.","The derivative of exp(x) is exp(x)."),
            "stationary":(s.S.EmptySet,"The derivative is positive throughout the interval.","Positive amplitude times exp(x) is strictly positive."),
            "extrema":((low,high),"The function is increasing; evaluate the two endpoints.","The positive derivative certifies the ordering."),
            "range":(s.Interval(low,high),"The continuous image is the closed interval between endpoint heights.",
                     "Use monotonicity and the intermediate value theorem."),
            "integral":(integral,"Integrate the exponential and constant terms separately.",
                        "Check with the difference of the nonconstant endpoint values plus the constant area."),
        }
    if model.form not in problem.graph.operations:
        raise OutsideScope("The required source-form task is missing.")
    entries["domain"]=(domain,"Use the stated closed interval or the union of the touching pieces.",
                       "Read both endpoints from the displayed rules.")
    if set(problem.graph.operations)-entries.keys():
        raise OutsideScope("The form cannot certify every visible task.")
    return Solution(problem,tuple(Inference(p.operation,p.uses,*entries[p.operation]) for p in problem.graph.parts))
