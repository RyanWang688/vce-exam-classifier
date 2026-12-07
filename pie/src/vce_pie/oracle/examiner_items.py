"""Original Examiner research items. Analytical reference calculations are authored separately."""

import sympy as s

from .examiner_author import (
    Assessment,
    Condition,
    Edition,
    Intent,
    Mark,
    MathematicalModel,
    Prompt,
    Question,
)
from .examiner_visual import Plot

Q = s.Rational
X = s.Symbol("x", real=True)
W = s.Symbol("w", real=True)


def entry(text, target, answer, working, scheme, alternative, misconception, uses=()):
    return (
        Prompt(text, len(scheme), target, uses),
        Mark(answer, working, scheme, alternative, misconception),
    )


def item(
    category,
    content,
    evidence,
    context,
    conditions,
    entries,
    figure=None,
    options=(),
    key=None,
):
    parts, answers = zip(*entries, strict=True)
    return Question(
        Intent(
            category,
            tuple(content),
            "Research hypothesis: interpret, connect and justify.",
            tuple(evidence),
        ),
        context,
        MathematicalModel(
            tuple(
                Condition(c, "printed condition or visual cross-reference")
                for c in conditions
            ),
            figure,
        ),
        Assessment(parts, answers, tuple(options), key),
    )


V1 = item(
    "visual",
    ("calculus", "functions"),
    ("G01", "S2"),
    "A community theatre monitors the energy stored in a battery during a rehearsal.",
    (
        "E is the stored energy in kilowatt-hours.",
        "t is the elapsed time in hours.",
        "At t = 0, E = 7 kilowatt-hours.",
        "The graph shows the rate of change of E with respect to t.",
    ),
    (
        entry(
            "Find E(2).",
            "first accumulation",
            15,
            "The battery gains 2 × 4 = 8 kilowatt-hours, so E(2) = 15.",
            ("Adds the first two hours of input to the initial 7 kilowatt-hours.",),
            "Use the constant power formula over the initial interval.",
            "Reporting the energy gained as the stored energy.",
        ),
        entry(
            "Determine the value of t for which E is greatest.",
            "stock turning point",
            4,
            "Power is positive before t = 4 and negative after it. E is greatest at four hours.",
            ("Identifies the sign change of power.", "Concludes the correct time."),
            "Compare storage on the rising and falling intervals.",
            "Selecting the time of greatest power.",
        ),
        entry(
            "Determine the greatest possible value of E.",
            "stock maximum",
            19,
            "The positive rectangle contributes 8 and the positive triangle contributes 4. The greatest stored energy is 19 kilowatt-hours.",
            (
                "Finds the accumulated positive power area of 12.",
                "Adds the initial stock to obtain 19.",
            ),
            "Use a piecewise antiderivative.",
            "Counting a triangle as a rectangle.",
            (0, 1),
        ),
        entry(
            "Find the change in E between 0 and 8.",
            "signed net",
            0,
            "The later negative areas are 4 and 8 kilowatt-hours, which cancel the earlier gain.",
            ("Uses signed areas after the zero.", "Reports zero net change."),
            "On this displayed interval the two halves have opposite signed areas.",
            "Adding unsigned areas.",
            (2,),
        ),
    ),
    Plot(
        "t (hours)",
        "Rate (kilowatts)",
        (0, 2, 4, 6, 8),
        (-4, -2, 0, 2, 4),
        (((0, 4), (2, 4), (4, 0), (6, -4), (8, -4)),),
    ),
)


V2 = item(
    "visual",
    ("functions", "calculus"),
    ("S1", "G04"),
    "Survey teams track signed positions along a straight transect.",
    (
        "t is the elapsed time in minutes.",
        "A is the position in metres.",
        "B is the position in metres.",
        "The graph shows A and B as functions of t.",
    ),
    (
        entry(
            "Find the point where A and B intersect.",
            "compare positions",
            (4, 9),
            "The solid and dashed traces meet at t = 4 and position 9.",
            (
                "Identifies simultaneous equal positions.",
                "Reads both coordinates from the visible axes.",
            ),
            "Solve the equality on either pair of adjacent linear segments.",
            "Equating the gradients rather than positions.",
        ),
        entry(
            "Determine the gradient of A at t = 6.",
            "local position rate",
            1,
            "The solid line rises from 9 to 13 across four minutes, giving 1 metre per minute.",
            ("Uses the gradient of the segment containing t = 6.",),
            "Read a rise of two metres over a two-minute grid interval.",
            "Using the gradient of the initial segment.",
        ),
        entry(
            "Find the average value of B from 0 to 4.",
            "linear average",
            11,
            "The dashed line has endpoint positions 13 and 9 over this interval. The average is 11 metres.",
            ("Obtains the two boundary heights.", "Uses the exact linear mean."),
            "Use the height at the midpoint of the interval.",
            "Finding average velocity rather than position.",
        ),
        entry(
            "Find the change in A between 0 and 8.",
            "difference",
            12,
            "The ending position is 13 metres and the initial position is 1 metre, so the change is 12 metres.",
            ("Subtracts the initial position from the final position.",),
            "Add the rises of the two solid segments.",
            "Reporting the final position as the change.",
        ),
    ),
    Plot(
        "t (minutes)",
        "Position (metres)",
        (0, 2, 4, 6, 8),
        (1, 3, 5, 7, 9, 11, 13),
        (((0, 1), (4, 9), (8, 13)), ((0, 13), (2, 11), (8, 5))),
    ),
)


V3 = item(
    "visual",
    ("calculus", "functions"),
    ("H03", "G01"),
    "",
    ("At x = 0, f = 3.", "The graph shows the rate of change of f with respect to x."),
    (
        entry(
            "Find f(2).",
            "recover level",
            3,
            "The positive and negative triangles on [0, 2] cancel, so f(2) = 3.",
            ("Uses equal signed areas and the initial ordinate.",),
            "Integrate the linear first segment.",
            "Reading the gradient ordinate as f(2).",
        ),
        entry(
            "Determine the value of x for which f is least.",
            "global minimum location",
            1,
            "The first zero of the rate is at x = 1 and changes from negative to positive. Its value is below both endpoints and the later maximum.",
            (
                "Reads the negative-to-positive crossing.",
                "Checks that the later decline stays above this minimum.",
            ),
            "Compare net signed areas at all stationary points and endpoints.",
            "Treating both stationary points as minima.",
        ),
        entry(
            "Determine the greatest possible value of f.",
            "global maximum value",
            8,
            "The stationary maximum is at x = 5. Starting from f(2) = 3, the rectangle contributes 4 and the next triangle contributes 1.",
            (
                "Identifies the positive-to-negative change and maximum location.",
                "Accumulates correctly to get 8.",
            ),
            "Use a piecewise antiderivative and compare endpoints.",
            "Adding the rate itself rather than accumulated change.",
            (0,),
        ),
        entry(
            "Find the change in f between 1 and 5.",
            "accumulation between turns",
            6,
            "From x = 1 to x = 5, the contributions are 1 + 4 + 1 = 6.",
            (
                "Partitions the required interval correctly.",
                "Adds the three nonnegative areas.",
            ),
            "Use f(5) − f(1) = 8 − 2.",
            "Including the negative triangles outside the interval.",
            (1, 2),
        ),
    ),
    Plot(
        "x",
        "Rate",
        (0, 1, 2, 3, 4, 5, 6),
        (-2, -1, 0, 1, 2),
        (((0, -2), (2, 2), (4, 2), (6, -2)),),
    ),
)


V4 = item(
    "visual",
    ("probability", "calculus"),
    ("G01", "G07"),
    "An archive measures the time taken to open a catalogue record.",
    ("The graph shows the relative density of T on its full support.",),
    (
        entry(
            "Find P(T ≤ 2).",
            "normalise early mass",
            Q(1, 4),
            "The first triangle has area 4 and the whole triangle has area 16. The probability is 1/4.",
            (
                "Finds the relevant part of the total area.",
                "Normalises by the whole area.",
            ),
            "The two triangular pieces have equal peak heights, so their masses are in the ratio 2:6.",
            "Using the graph's relative height as a probability.",
        ),
        entry(
            "Find P(T ≤ 4 | T > 2).",
            "conditional visual mass",
            Q(5, 9),
            "At t = 4 the height is 8/3. The trapezium from 2 to 4 has area 20/3. Divide by 12, the right-hand mass.",
            (
                "Reads or interpolates the ordinate at 4.",
                "Finds the trapezium mass.",
                "Conditions on the right-hand triangle.",
            ),
            "Subtract the tail triangle from the right-hand mass and divide by 12.",
            "Dividing by the full area instead of the conditioning mass.",
        ),
        entry(
            "Determine the expected value of T.",
            "mean of triangular density",
            Q(10, 3),
            "The horizontal coordinate of the triangle's centroid is (0 + 2 + 8)/3 = 10/3 seconds.",
            (
                "Identifies the first moment of the normalised density.",
                "Gets 10/3 seconds.",
            ),
            "Integrate t times the normalised density on both intervals.",
            "Using the mode at 2 seconds as the mean.",
        ),
    ),
    Plot(
        "t (seconds)",
        "Relative density",
        (0, 2, 4, 6, 8),
        (0, 1, 2, 3, 4),
        (((0, 0), (2, 4), (8, 0)),),
    ),
)


C1 = item(
    "modelling",
    ("algebra", "functions", "calculus"),
    ("H01",),
    "A horticulturist places a rectangular growing bed against an existing wall.",
    (
        "Only the two widths and the opposite length require fencing.",
        "There are 26 metres of fencing available, all of which is used.",
        "The width is w metres and the length is L metres.",
        "The model applies for 2 ≤ w ≤ 7.",
    ),
    (
        entry(
            "Find the rule for area.",
            "conservation of fencing",
            26 * W - 2 * W**2,
            "The fence gives 2w + L = 26. Hence the area is w(26 − 2w) square metres.",
            ("Establishes the fencing constraint.", "Eliminates L from the area."),
            "Use the remaining length after fencing both widths.",
            "Using all four edges in the fencing equation.",
        ),
        entry(
            "Determine the value of w for which area is greatest.",
            "feasible optimiser",
            Q(13, 2),
            "The derivative is 26 − 4w, giving w = 13/2 metres. It is an admissible maximum of the concave quadratic.",
            (
                "Finds the stationary width or vertex.",
                "Checks feasibility and the direction of curvature.",
            ),
            "Complete the square in the area function.",
            "Optimising the length instead of the area.",
            (0,),
        ),
        entry(
            "Find the greatest possible value of area.",
            "attained area",
            Q(169, 2),
            "At w = 13/2, the length is 13 and the area is 169/2 square metres.",
            ("Evaluates the feasible maximum in square metres.",),
            "Use the constant term of the completed-square form.",
            "Confusing the width with the area.",
            (1,),
        ),
        entry(
            "Find all values of w for which area = 80.",
            "feasible inverse",
            (5,),
            "Factoring gives (w − 5)(w − 8) = 0. Only w = 5 metres satisfies the permitted width.",
            ("Finds both algebraic roots.", "Rejects the out-of-domain value."),
            "Intersect the area parabola with the target and check the permitted interval.",
            "Accepting both algebraic roots.",
            (0,),
        ),
    ),
)


C2 = item(
    "modelling",
    ("calibration", "calculus", "exponential"),
    ("S2", "H08"),
    "A technician models the amount of tracer remaining in a recirculating test loop.",
    (
        "t is the elapsed time in hours.",
        "M is the mass in milligrams.",
        "The model applies for 0 ≤ t ≤ 12.",
        "The model applies for 0 < k ≤ 1.",
        "Let M(t) = 64e^(−kt).",
        "At t = 4, M = 16.",
    ),
    (
        entry(
            "Find the constant k.",
            "parameter from measurement",
            s.log(2) / 2,
            "From 16 = 64e^(−4k), taking logarithms gives k = ln(2)/2 per hour.",
            (
                "Uses the measured value with elapsed time.",
                "Solves for the admissible positive parameter.",
            ),
            "Two halvings in four hours give a half-life of two hours.",
            "Using the fraction remaining as the exponent.",
        ),
        entry(
            "Find M(8).",
            "post-calibration value",
            4,
            "Four half-lives leave 64/16 = 4 milligrams.",
            ("Obtains the correct later mass.",),
            "Square the factor 16/64 over two successive four-hour intervals.",
            "Repeating subtraction of the same mass.",
            (0,),
        ),
        entry(
            "Determine the value of t for which M = 8.",
            "threshold inversion",
            6,
            "Eight milligrams is one eighth of the initial amount, equivalent to three half-lives or six hours.",
            ("Identifies the target mass ratio.", "Finds the unique admissible time."),
            "Solve the logarithmic equation after substituting the fitted k.",
            "Treating the mass as proportional to elapsed time.",
            (0,),
        ),
        entry(
            "Find the gradient of M at t = 8.",
            "physical decay rate",
            -2 * s.log(2),
            "The differential rate is −kM. At eight hours it is −2ln(2) milligrams per hour.",
            (
                "Differentiates the fitted rule.",
                "Evaluates the signed instantaneous rate.",
            ),
            "Use the constant fractional decay rate multiplied by current mass.",
            "Giving the unsigned rate of loss.",
            (0, 1),
        ),
        entry(
            "Find the average value of M from 0 to 4.",
            "time-average mass",
            24 / s.log(2),
            "The integrated mass is (64/k)(1 − 1/4) = 96/ln(2). Divide by four hours.",
            ("Finds the accumulated mass-time quantity.", "Divides by the duration."),
            "Use the identity M′ = −kM to evaluate the integral from the endpoint masses.",
            "Averaging the two endpoint values of a curved model.",
            (0,),
        ),
    ),
)


C3 = item(
    "modelling",
    ("algebra", "constraints"),
    ("G08", "S2"),
    "A conservator prepares an aqueous blend for a cleaning trial.",
    (
        "The mixture contains 15 litres in total.",
        "The weaker stock is 4% solute and the stronger stock is 10% solute.",
        "The target mixture is 8% solute.",
        "The two volumes add without loss.",
        "The weaker and stronger stocks cost 3 and 5 dollars per litre respectively.",
    ),
    (
        entry(
            "Find the volume of stronger stock required.",
            "solute conservation",
            10,
            "If x is the strong stock, 0.10x + 0.04(15 − x) = 0.08 × 15. This gives x = 10 litres.",
            (
                "Writes the solute balance with the total-volume constraint.",
                "Finds an admissible split.",
            ),
            "The target is two-thirds of the way from 4% to 10%.",
            "Taking an unweighted average of the stock concentrations.",
        ),
        entry(
            "Find the total cost of the stocks used.",
            "weighted cost",
            65,
            "The five litres of weak stock cost 15 dollars and the ten strong litres cost 50 dollars.",
            ("Uses both ingredient volumes.", "Calculates the 65 dollar cost."),
            "Start with 15 litres at 3 dollars per litre and add the 2 dollar premium for 10 litres.",
            "Using the strong-stock price for every litre.",
            (0,),
        ),
        entry(
            "Calculate the amount remaining from a budget of 70 dollars.",
            "budget comparison",
            5,
            "70 − 65 = 5 dollars remain.",
            ("Uses the budget less the calculated cost.",),
            "Subtract the weak and strong costs in succession.",
            "Subtracting the budget from the cost.",
            (1,),
        ),
    ),
)


C4 = item(
    "modelling",
    ("cubic", "kinematics", "calculus"),
    ("S5", "H09"),
    "A field team models the signed position of a floating marker relative to a fixed reference.",
    (
        "t is the elapsed time in minutes.",
        "D is the signed position in metres.",
        "The model applies for 0 ≤ t ≤ 6.",
        "Let D(t) = t³ − 9t² + 18t.",
    ),
    (
        entry(
            "Find D(2).",
            "read model",
            8,
            "At two minutes the position is 8 − 36 + 36 = 8 metres.",
            (
                "Substitutes the elapsed time into the signed-position model.",
                "Gives 8 metres relative to the reference.",
            ),
            "Use the factored rule t(t − 3)(t − 6).",
            "Confusing signed position with time.",
        ),
        entry(
            "Find the gradient of D at t = 3.",
            "instantaneous velocity",
            -9,
            "D′(t) = 3t² − 18t + 18. D′(3) = −9 metres per minute.",
            ("Differentiates all terms.", "Evaluates with the correct negative sign."),
            "Differentiate the factored rule and evaluate at its central root.",
            "Using D(3)/3.",
        ),
        entry(
            "Find all values of t for which D = 0.",
            "all reference crossings",
            (0, 3, 6),
            "Factor D(t) as t(t − 3)(t − 6). All three roots lie in the stated interval.",
            (
                "Obtains a correct factored expression or equivalent.",
                "Lists all three admissible times, including endpoints.",
            ),
            "Use symmetry around t = 3 together with the endpoint substitutions.",
            "Dividing by t and omitting the initial crossing.",
        ),
        entry(
            "Determine the greatest possible value of D.",
            "constrained maximum",
            6 * s.sqrt(3),
            "Put u = t − 3. Then D = u³ − 9u, with stationary inputs u = ±√3. The negative input gives 6√3 metres, higher than the other critical value or the endpoints.",
            (
                "Finds the two candidate stationary inputs.",
                "Compares with relevant endpoints.",
                "Reports the exact maximum.",
            ),
            "Solve D′(t) directly and substitute the local maximum into the original cubic.",
            "Choosing the largest t as the largest position.",
            (1, 2),
        ),
    ),
)


A1 = item(
    "choice",
    ("conditional probability",),
    ("G05", "G07"),
    "An engineering laboratory compares calibration outcomes for indoor and outdoor sensors.",
    (
        "Of the 30 outdoor sensors, 9 failed calibration.",
        "Of the 20 indoor sensors, 4 failed calibration.",
        "One item is selected at random from the combined sample.",
    ),
    (
        entry(
            "Find the probability that it failed calibration given that it is one of the outdoor sensors.",
            "condition on population",
            Q(3, 10),
            "There are nine failures among the thirty outdoor sensors.",
            ("Selects B, 3/10.",),
            "Restrict the sample space to the outdoor group and take the frequency.",
            "A uses all sensors as denominator, C reverses the condition, D takes the complement, and E pools failures.",
        ),
    ),
    options=("9/50", "3/10", "9/13", "7/10", "13/50"),
    key="B",
)


A2 = item(
    "choice",
    ("chain rule",),
    ("G05",),
    "",
    ("Let f(x) = ln(x² + 1).",),
    (
        entry(
            "Find the gradient of f at x = 2.",
            "chain rule",
            Q(4, 5),
            "The derivative is 2x/(x² + 1), so the gradient at x = 2 is 4/5.",
            ("Selects D, 4/5.",),
            "Use the derivative of ln(u) with u = x² + 1.",
            "A drops the derivative of the inner rule, B drops its factor 2, C drops the denominator, and E differentiates as though f were ln(x).",
        ),
    ),
    options=("1/5", "2/5", "4", "4/5", "1/2"),
    key="D",
)


H1 = item(
    "synthesis",
    ("functions", "calculus", "geometry"),
    ("G08", "G09"),
    "",
    ("Let f(x) = −x² + 6x.", "Let g(x) = 2x.", "The model applies for 0 ≤ x ≤ 6."),
    (
        entry(
            "Find the positive value of x for which f = g.",
            "intersection for boundaries",
            4,
            "Equating the functions gives x(4 − x) = 0. The positive solution is x = 4.",
            ("Forms the equality correctly.", "Identifies the positive solution."),
            "Read the second root of the factorised difference.",
            "Returning the zero endpoint when a positive input is required.",
        ),
        entry(
            "Find the area enclosed by the graphs of f and g.",
            "area between distinct rules",
            Q(32, 3),
            "On [0, 4] the difference is 4x − x². Its antiderivative is 2x² − x³/3, giving 32/3 square units.",
            (
                "Uses both intersection bounds.",
                "Integrates the upper-minus-lower rule.",
                "Reports exact geometric area.",
            ),
            "Integrate each graph over the shared interval and subtract.",
            "Using the area beneath f alone.",
            (0,),
        ),
        entry(
            "Find the equation of the tangent to the graph of f at x = 4.",
            "transfer to local linear structure",
            16 - 2 * X,
            "At x = 4, f = 8 and its derivative is −2. The tangent is y = 16 − 2x.",
            (
                "Finds the contact ordinate and gradient.",
                "Writes a full tangent equation.",
            ),
            "Use the point-slope form y − 8 = −2(x − 4).",
            "Giving the gradient only.",
            (0,),
        ),
        entry(
            "Find the horizontal intercept of the tangent to f at x = 4.",
            "extension of tangent",
            8,
            "Setting 16 − 2x = 0 gives horizontal intercept 8.",
            ("Gives the correct horizontal coordinate.",),
            "Move four units right from the contact to descend eight units.",
            "Imposing the curve's x-domain on its extended tangent.",
            (2,),
        ),
    ),
)


H2 = item(
    "synthesis",
    ("probability", "calculus", "binomial"),
    ("G01", "G07"),
    "A materials laboratory times the opening of flexible seals.",
    (
        "T is the elapsed time in seconds.",
        "Let f(x) = 3x²/8.",
        "The model applies for 0 ≤ x ≤ 2.",
        "The density of T is given by f over the stated interval and is zero elsewhere.",
        "The experiment uses 4 independently selected items.",
        "Let X be the number of items for which T ≤ 1.",
    ),
    (
        entry(
            "Find P(T ≤ 1).",
            "continuous event",
            Q(1, 8),
            "An antiderivative is x³/8. Evaluate it from zero to one.",
            ("Integrates the density.", "Gets 1/8."),
            "Rescale the integral on the full support by a factor of (1/2)³.",
            "Substituting into the density.",
        ),
        entry(
            "Find P(T ≤ 3/2 | T > 1).",
            "conditional continuous event",
            Q(19, 56),
            "The joint mass is 27/64 − 1/8 = 19/64. The mass after one second is 7/8, giving 19/56.",
            (
                "Identifies the intersection interval.",
                "Calculates its mass.",
                "Divides by the conditioning mass.",
            ),
            "Subtract the conditional upper tail from one.",
            "Using the entire distribution as denominator.",
            (0,),
        ),
        entry(
            "Find P(X ≥ 1).",
            "continuous to discrete",
            Q(1695, 4096),
            "X has four trials with success chance 1/8. Take 1 − (7/8)⁴ = 1695/4096.",
            (
                "Identifies the binomial chance and independence.",
                "Computes the complement of no successes.",
            ),
            "Sum the four positive binomial probability masses.",
            "Using four times the single-item probability for at least one.",
            (0,),
        ),
        entry(
            "Find the expected value of X.",
            "binomial expectation",
            Q(1, 2),
            "The mean count is 4 × 1/8 = 1/2.",
            ("Uses the correct per-item contribution to the expected count.",),
            "Add the means of the four indicator variables.",
            "Treating expectation as a probability of at least one.",
            (0,),
        ),
    ),
)


FLAGSHIP = (V1, V2, V3, V4, C1, C2, C3, C4, A1, A2, H1, H2)


def choice(conditions, text, target, answer, opts, letter, explanation, error):
    return item(
        "choice",
        (target,),
        (),
        "",
        conditions,
        (
            entry(
                text,
                target,
                answer,
                explanation,
                (f"Selects {letter}.",),
                explanation,
                error,
            ),
        ),
        options=opts,
        key=letter,
    )


def binomial(n, p):
    return (
        f"There are {n} independent trials, each with probability {p} of success.",
        "Let X be the number of successes.",
    )


SUPPLEMENT = (
    choice(
        ("Let f(x) = x³ + 2.",),
        "Find the value of x for which f = 10.",
        "cubic inverse",
        2,
        ("-2", "2", "3", "8", "10"),
        "B",
        "Subtract 2 and take the real cube root.",
        "Returning the transformed output rather than the input.",
    ),
    choice(
        ("Let f(x) = 16 − (x − 3)².", "The model applies for 0 ≤ x ≤ 5."),
        "Find the value of x for which f is greatest.",
        "quadratic vertex",
        3,
        ("0", "2", "3", "5", "16"),
        "C",
        "The squared term is least at 3, inside the domain.",
        "Confusing the height 16 with its location.",
    ),
    choice(
        ("Let f(x) = 11 − (x − 4)².", "The model applies for 0 ≤ x ≤ 3."),
        "Find the greatest possible value of f.",
        "bounded endpoint maximum",
        10,
        ("0", "3", "7", "10", "11"),
        "D",
        "The function rises over the admitted interval, so f(3) = 10.",
        "Using the unrestricted vertex.",
    ),
    choice(
        ("Let f(x) = x².",),
        "Find the average value of f from 0 to 3.",
        "integral mean",
        3,
        ("1", "3", "9/2", "9", "27"),
        "B",
        "The integral is 9 and the interval length is 3.",
        "Averaging endpoints or omitting the division by length.",
    ),
    choice(
        ("Let f(x) = 1/(x + 1).",),
        "Find the total area under f from 0 to 3.",
        "logarithmic area",
        s.log(4),
        ("ln(2)", "ln(3)", "ln(4)", "3", "1/4"),
        "C",
        "Use the logarithmic antiderivative and the two boundary values.",
        "Using the endpoint height as the area.",
    ),
    choice(
        ("Let f(x) = 5e^(2x).",),
        "Find the gradient of f at x = 0.",
        "exponential derivative",
        10,
        ("0", "2", "5", "10", "25"),
        "D",
        "The chain factor 2 multiplies the value 5.",
        "Omitting the chain factor.",
    ),
    choice(
        ("Let f(x) = 3x − x².",),
        "Find the change in f between 1 and 4.",
        "signed algebraic change",
        -6,
        ("−6", "−4", "−2", "2", "6"),
        "A",
        "Subtract f(1) = 2 from f(4) = −4.",
        "Discarding the direction of the change.",
    ),
    choice(
        binomial(4, "1/2"),
        "Find P(X = 2).",
        "exact binomial mass",
        Q(3, 8),
        ("1/16", "1/4", "3/8", "1/2", "3/4"),
        "C",
        "There are six sequences, each with probability 1/16.",
        "Failing to count the six successful arrangements.",
    ),
    choice(
        binomial(4, "1/4"),
        "Find P(X ≥ 1).",
        "binomial complement",
        Q(175, 256),
        ("1/4", "27/64", "81/256", "175/256", "1"),
        "D",
        "Subtract (3/4)⁴ from 1.",
        "Using the probability of no successes.",
    ),
    choice(
        binomial(3, "1/2"),
        "Find P(X = 3 | X ≥ 2).",
        "conditional binomial",
        Q(1, 4),
        ("1/8", "1/4", "3/8", "1/2", "3/4"),
        "B",
        "The conditional event includes one three-success and three two-success outcomes.",
        "Using the unconditioned chance.",
    ),
    choice(
        binomial(6, "2/5"),
        "Find the expected value of X.",
        "expectation",
        Q(12, 5),
        ("2/5", "6/5", "12/5", "18/5", "4"),
        "C",
        "The mean is 6 times the trial success probability.",
        "Using the failure rather than success probability.",
    ),
    choice(
        ("Let f(x) = (x + 1)² + 2.", "The model applies for 0 ≤ x ≤ 3."),
        "Find the least possible value of f.",
        "minimum constrained by domain",
        3,
        ("0", "2", "3", "6", "18"),
        "C",
        "The increasing function is lowest at x = 0, where its value is 3.",
        "Using the excluded vertex at x = −1.",
    ),
    choice(
        ("Let f(x) = (x² − 1)/(x − 1).",),
        "Find f(2).",
        "rational evaluation",
        3,
        ("1", "2", "3", "4", "5"),
        "C",
        "At 2 the numerator is 3 and the denominator is 1.",
        "Cancelling unmatched additive terms.",
    ),
    choice(
        ("Let f(x) = ln(x).",),
        "Find the value of x for which f = 1.",
        "logarithmic inverse",
        s.E,
        ("1", "2", "e^(1)", "e^(2)", "ln(2)"),
        "C",
        "Exponentiating gives x = e.",
        "Treating the logarithm value as its input.",
    ),
    choice(
        ("Let f(x) = sin(x).",),
        "Find the gradient of f at x = 0.",
        "trigonometric derivative",
        1,
        ("−1", "0", "1/2", "1", "π"),
        "D",
        "The derivative is cos(x), equal to 1 at zero.",
        "Evaluating the original sine instead of the derivative.",
    ),
    choice(
        ("Let f(x) = 1/(x + 1).",),
        "Find the gradient of f at x = 1.",
        "reciprocal derivative",
        Q(-1, 4),
        ("−1", "−1/2", "−1/4", "1/4", "1/2"),
        "C",
        "Differentiate to −1/(x + 1)² and then substitute.",
        "Omitting the negative sign from the reciprocal derivative.",
    ),
    choice(
        ("The model applies for 0 ≤ k ≤ 5.", "Let f(x) = kx + 2.", "At x = 4, f = 14."),
        "Find the constant k.",
        "calibration from slope",
        3,
        ("1", "2", "3", "4", "7/2"),
        "C",
        "The four-unit rise in x corresponds to a 12-unit rise in f.",
        "Including the intercept in the gradient.",
    ),
    choice(
        (
            "Let f(x) = −x² + 2x + 3.",
            "Let g(x) = 3 − x.",
            "The model applies for 0 ≤ x ≤ 6.",
        ),
        "Find the positive value of x for which f = g.",
        "intersection of rules",
        3,
        ("0", "1", "2", "3", "5"),
        "D",
        "The difference is x(3 − x), and its positive root is 3.",
        "Selecting the intercept common to both graphs rather than the positive crossing.",
    ),
)


E1 = item(
    "written",
    ("quadratic", "algebra"),
    ("G02",),
    "",
    ("Let g(x) = 2x² − 8x + 3.", "The model applies for 0 ≤ x ≤ 5."),
    (
        entry(
            "Find the least possible value of g.",
            "completing the square",
            -5,
            "g(x) = 2(x − 2)² − 5, with the vertex admitted.",
            (
                "Obtains an equivalent vertex form or derivative.",
                "Reports the attained minimum.",
            ),
            "Set the derivative to zero and check endpoints.",
            "Reporting 2 instead of −5.",
        ),
        entry(
            "Find all values of x for which g = 3.",
            "level set",
            (0, 4),
            "The equation reduces to 2x(x − 4) = 0.",
            (
                "Forms and solves the quadratic equation.",
                "Retains both values in the stated domain.",
            ),
            "Use symmetry about x = 2 after finding the first solution.",
            "Omitting the boundary root because the prompt says all values.",
        ),
    ),
)


E2 = item(
    "written",
    ("probability",),
    ("G07",),
    "",
    binomial(3, "1/3"),
    (
        entry(
            "Find P(X ≥ 1).",
            "complement",
            Q(19, 27),
            "Take one minus the chance of zero successes, (2/3)³.",
            ("Identifies the complement event.", "Obtains 19/27."),
            "Sum the three positive binomial masses.",
            "Multiplying the single-trial chance by the number of trials.",
        ),
        entry(
            "Find the expected value of X.",
            "expected count",
            1,
            "The mean is 3 times 1/3.",
            ("Gives the correct expected count.",),
            "Add the expectations of the three Bernoulli indicators.",
            "Interpreting expectation as a probability.",
        ),
    ),
)


E3 = item(
    "written",
    ("functions", "calculus"),
    ("J03",),
    "",
    ("Let f(x) = x³ − 3x.", "The model applies for −2 ≤ x ≤ 2."),
    (
        entry(
            "Find all values of x for which f = 0.",
            "factor and solve",
            (-s.sqrt(3), 0, s.sqrt(3)),
            "The factorisation is x(x² − 3), so there are three admissible roots.",
            (
                "Finds the factor x.",
                "Retains zero and both real square-root solutions.",
            ),
            "Solve the two factors separately.",
            "Dividing by x loses the zero root.",
        ),
        entry(
            "Find the gradient of f at x = 0.",
            "rate at central root",
            -3,
            "The derivative is 3x² − 3, giving gradient −3 at the origin.",
            ("Obtains the signed gradient.",),
            "Use the first-degree term for the rate at the origin.",
            "Using the cubic coefficient as the gradient.",
            (0,),
        ),
        entry(
            "Find the equation of the tangent to the graph of f at x = 0.",
            "tangent through a known root",
            -3 * X,
            "The contact is the origin and the slope is −3, so y = −3x.",
            (
                "Uses the contact coordinate and correct slope.",
                "States the full equation.",
            ),
            "Write the point-slope form with both contact coordinates zero.",
            "Reporting a nonzero intercept from the cubic curve.",
            (0, 1),
        ),
        entry(
            "Find the average value of f from −2 to 2.",
            "odd symmetry",
            0,
            "The integrals over the two symmetric halves of this odd function cancel.",
            ("Uses symmetry or an equivalent exact integral.",),
            "Evaluate x⁴/4 − 3x²/2 at both endpoints, then divide by the interval length.",
            "Adding unsigned areas when asked for an average.",
        ),
    ),
)


E4 = item(
    "written",
    ("trigonometric functions", "calculus"),
    ("H03", "J05"),
    "",
    ("Let f(x) = 4 + 2cos(π x/3).", "The model applies for 0 ≤ x ≤ 6."),
    (
        entry(
            "Find f(0).",
            "starting level",
            6,
            "Cosine is one at zero, so the starting level is 6.",
            ("Gives exactly 6.",),
            "Read the centre plus amplitude.",
            "Giving only the amplitude.",
        ),
        entry(
            "Find all values of x for which f = 4.",
            "exact crossings",
            (Q(3, 2), Q(9, 2)),
            "The cosine must be zero over one period. This occurs at angles π/2 and 3π/2.",
            (
                "Identifies both cosine arguments in the stated period.",
                "Converts them into admissible x values.",
            ),
            "Use the quarter-period and three-quarter-period locations.",
            "Reporting the angles instead of the x coordinates.",
        ),
        entry(
            "Find the gradient of f at x = 1.",
            "chain factor",
            -s.pi * s.sqrt(3) / 3,
            "Differentiate to −(2π/3)sin(πx/3), then use sin(π/3) = √3/2.",
            (
                "Includes the inside derivative and negative sign.",
                "Gives the exact simplified gradient.",
            ),
            "Keep the exact unsimplified product of the slope factor and sine value.",
            "Omitting the input scaling.",
        ),
        entry(
            "Determine the greatest possible value of f.",
            "attainment of upper bound",
            6,
            "The cosine cannot exceed one. Both x = 0 and x = 6 attain one.",
            (
                "Establishes the upper bound.",
                "Shows it is attained in the stated interval.",
            ),
            "Use a period sketch to identify both endpoint peaks.",
            "Concluding no maximum because it is attained at more than one input.",
            (0,),
        ),
    ),
)


E5 = item(
    "written",
    ("continuous probability", "calculus"),
    ("G01", "J02"),
    "",
    (
        "Let f(x) = x/8.",
        "The model applies for 0 ≤ x ≤ 4.",
        "The density of T is given by f over the stated interval and is zero elsewhere.",
    ),
    (
        entry(
            "Find P(T ≤ 2).",
            "area of a triangular probability interval",
            Q(1, 4),
            "The area from zero to two is half the base 2 times the height 1/4, giving 1/4.",
            ("Identifies the required probability interval.", "Computes the area."),
            "Integrate x/8 exactly between zero and two.",
            "Using only the density ordinate at the upper bound.",
        ),
        entry(
            "Find P(T ≥ 3 | T ≥ 2).",
            "conditional tail",
            Q(7, 12),
            "The mass above 3 is 7/16 and the mass above 2 is 3/4. Their ratio is 7/12.",
            (
                "Uses the intersection tail from 3 to 4.",
                "Obtains the conditioning mass.",
                "Computes the exact ratio.",
            ),
            "Use one minus the conditional probability of the interval from 2 to 3.",
            "Using the entire distribution as the denominator.",
            (0,),
        ),
        entry(
            "Find the expected value of T.",
            "exact first moment",
            Q(8, 3),
            "Integrate x times the density x/8 from zero to four, obtaining 8/3.",
            ("Sets up the first moment with the factor x.", "Evaluates it as 8/3."),
            "Use the horizontal coordinate of the triangular area's centroid.",
            "Integrating the density by itself and obtaining one.",
        ),
    ),
)


EXAM_ONE_EXTRAS = (E1, E2, E3, E4, E5)


def editions():
    flagship = Edition(
        "Flagship questions",
        15,
        90,
        (
            "This booklet contains original written and multiple-choice research questions.",
            "Show working for written responses. Give exact values unless stated otherwise.",
            "The proposed working time is a research estimate.",
        ),
        (("Flagship collection", FLAGSHIP),),
    )
    one = Edition(
        "Examination 1 · internal research paper",
        15,
        60,
        (
            "Answer all questions. All working must be shown where a method is requested.",
            "Technology and notes are not permitted. Use the Mathematical Methods formula sheet supplied for the session.",
            "Give exact answers unless otherwise specified.",
        ),
        (("Written response", (E1, E2, E3, V2, E4, C1, E5)),),
    )
    two = Edition(
        "Examination 2 · internal research paper",
        15,
        120,
        (
            "Answer every question. Record one choice per question in Section A.",
            "Show mathematical reasoning in Section B and give exact answers unless otherwise specified.",
            "Use only the examination technology and reference material approved for your research session.",
            "Use the Mathematical Methods formula sheet supplied for the session.",
        ),
        (
            ("Section A · 20 marks", (A1, A2, *SUPPLEMENT)),
            ("Section B · 60 marks", (V4, C3, V3, V1, H1, H2, C2, C4)),
        ),
    )
    if (one.marks, two.marks, len(two.sections[0][1])) != (40, 80, 20):
        raise ValueError("The research papers do not meet the frozen mark allocations.")
    if any(a == b for a in one.items() for b in two.items()):
        raise ValueError("The two research examinations share a complete question.")
    return {"flagship": flagship, "exam-1": one, "exam-2": two}
