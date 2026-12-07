"""Development-only mechanism prototypes and analytical references."""

from dataclasses import dataclass

import sympy as s

from .modelling import compile_copy, emit
from .vector import Graph, Trace


@dataclass(frozen=True)
class Prototype:
    name: str
    context: str
    mathematics: str
    answer: tuple
    proof: str
    marking: tuple[str, ...]
    mechanism: str
    graph: Graph | None = None
    table: tuple = ()

    def student(self):
        model = compile_copy(self.mathematics.strip())
        return emit(model, self.context)


PROTOTYPES = (
    Prototype(
        "Reservoir regulator",
        "A reservoir initially holds 14 litres. Its pump is operated for six minutes. A gives net inflow in litres per minute. The reserve threshold never binds.",
        """
Domain t = [0, 6]
Figure: graph t | minute | litre/minute
Find switch = root(TraceA, t) [2 marks]
Find largest = 14 + integral(TraceA, t, 0, switch) [2 marks]
""",
        (s.Integer(3), s.Integer(23)),
        "The printed points lie on a line of gradient −2 with vertical intercept 6. The signed flow changes from positive to negative at 3 min. The positive triangle contributes 9 L.",
        (
            "Establish the flow zero and its sign change.",
            "Use accumulated volume, including initial stock.",
        ),
        "Read the condition for a stock turning point, then accumulate to that time.",
        Graph(
            (0, 6),
            (-12, 12),
            ("minute", "litre/minute"),
            (Trace("A", ((0, 6, (6, 2, -2, -6)),)),),
        ),
    ),
    Prototype(
        "Two track robots",
        "Two robots travel along the same rail for six seconds. A and B show their measured distance from the same end in metres. Find when and where they meet.",
        """
Domain t = [0, 6]
Figure: graph t | second | metre
Find meet = root(TraceA - TraceB, t) [2 marks]
Find place = value(TraceA, t, meet) [1 mark]
""",
        (s.Integer(4), s.Integer(9)),
        "The first starts at 1 m and advances at 2 m/s. The second starts at 13 m and retreats at 1 m/s. A 12 m gap closes at 3 m/s and position is then 9 m.",
        (
            "Compare by same time, and solve for equal positions.",
            "Substitute into either observed position.",
        ),
        "Convert a comparison of two position curves into a root of their difference.",
        Graph(
            (0, 6),
            (0, 15),
            ("second", "metre"),
            (
                Trace("A", ((0, 6, (1, 5, 9, 13)),)),
                Trace("B", ((0, 6, (13, 11, 9, 7)),)),
            ),
        ),
    ),
    Prototype(
        "Greenhouse cycle",
        "Within the first half-day, a ventilation cycle is modelled without changing the baseline. Time is in hours and temperature in degrees Celsius. Find the time to the first crossing of the threshold, and the full cycle length.",
        """
Domain t = [0, 6]
Given frequency = pi/6
Given temperature = 18 + 4*cos(frequency*t)
Find thresholdTime = root(temperature-20, t) [2 marks]
Find cycleLength = period(frequency) [1 mark]
""",
        (s.Integer(2), s.Integer(12)),
        "The cosine is decreasing on an argument interval from 0 to π. The target lies at cos = 1/2, or argument π/3. A full cycle changes the argument by 2π.",
        (
            "Choose the unique admissible cosine angle.",
            "Convert angular increment to hours.",
        ),
        "Constrain periodic inversion to the observed cycle branch.",
    ),
    Prototype(
        "Dye clearance",
        "A sealed circulation loop starts with 80 mg of dye. The amount halves every four hours, without further input. Find when 10 mg remains and the instantaneous change in milligrams per hour then.",
        """
Domain t = [0, 20]
Given amount = 80*exp(-log(2)*t/4)
Find time = root(amount-10, t) [2 marks]
Find change = rate(amount, t, time) [2 marks]
""",
        (s.Integer(12), -5 * s.log(2) / 2),
        "Three halvings reduce 80 to 10, taking 12 h. The instantaneous fractional rate is −log(2)/4 per hour.",
        (
            "Identify the threshold from the decreasing exponential.",
            "Use the derivative at the threshold and retain its negative sign.",
        ),
        "Find an event time by inversion and use it in a later derivative.",
    ),
    Prototype(
        "Inspection spend",
        "A pilot projects 32 dollars of avoided rework for each additional hour of checks and a staffing cost equal to twice the square of the hours, in dollars. At most 10 hours can be booked. Find the best duration and expected net benefit under the pilot model.",
        """
Domain hours = [0, 10]
Given benefit = 32*hours - 2*hours^2
Find duration = maximiser(benefit, hours) [2 marks]
Find net = value(benefit, hours, duration) [1 mark]
""",
        (s.Integer(8), s.Integer(128)),
        "The net benefit can be written as 128 − 2(hours−8)², so its feasible maximum is 128 dollars.",
        (
            "Use the constrained net objective to justify the best duration.",
            "Evaluate the benefit in dollars.",
        ),
        "Set and optimise a realistic objective under a resource cap.",
    ),
    Prototype(
        "Fence against a wall",
        "A rectangular nursery plot borders a wall and needs fence on the remaining three sides. Fourteen metres of fence are used. The perpendicular depth is restricted to 1–4 metres by access lanes. Find the depths which give exactly 24 square metres, then the greatest possible area.",
        """
Domain depth = [1, 4]
Given area = depth*(14-2*depth)
Find compatible = zeros(area-24, depth) [2 marks]
Find maximum = peak(area, depth) [2 marks]
""",
        ((s.Integer(3), s.Integer(4)), s.Rational(49, 2)),
        "The depth equation factors into −2(depth−3)(depth−4). The axis of symmetry of the concave area graph is depth 7/2, within the domain.",
        (
            "Find both feasible depths including the boundary.",
            "Check the interior maximum against the interval.",
        ),
        "Eliminate a dimension, preserve both inverse solutions and compare constrained extrema.",
    ),
    Prototype(
        "Service waiting times",
        "A trial uses a nonnegative relative density for waiting time in minutes. Curve A gives the shape on the full interval; the density is zero outside it. Find the normalisation multiplier and the chance of a wait of at most two minutes.",
        """
Domain t = [0, 6]
Figure: graph t | minute | relative density
Find factor = 1 / mass(TraceA, t) [2 marks]
Find chance = factor*integral(TraceA, t, 0, 2) [2 marks]
""",
        (s.Rational(1, 18), s.Rational(7, 27)),
        "The plotted values determine the quadratic 3t − t²/2. Its antiderivative is 3t²/2 − t³/6. Total and target areas are 18 and 14/3, respectively.",
        (
            "Normalise with the entire nonnegative support.",
            "Use the calibrated subinterval mass.",
        ),
        "Transfer from visible function estimation to exact probability with a mass constraint.",
        Graph(
            (0, 6),
            (0, 12),
            ("minute", "relative density"),
            (Trace("A", ((0, 6, (0, 6, 6, 0)),)),),
        ),
    ),
    Prototype(
        "Calibration retest",
        "Rows of the recorded trial are routine and high-load calibrations, in that order. Columns are pass and fail. The trial rates are used for another high-load calibration. A retest averts half of failures, with an avoided loss of 80 dollars per prevented failure. Find the failure risk and the highest retest fee per calibration with no increase in expected cost.",
        """
Figure: table
Find risk = probability(cell(2, 2), cell(2, 1)+cell(2, 2)) [2 marks]
Find fee = risk*80/2 [2 marks]
""",
        (s.Rational(7, 10), s.Integer(28)),
        "The high-load population has 6 passes and 14 failures. Half of its 7/10 failure risk incurs the 80-dollar saving when a failure is prevented.",
        (
            "Use high-load observations as the denominator.",
            "Multiply prevention chance by loss avoided, then state the maximum fee.",
        ),
        "Condition on the applicable population before weighting a prevention decision.",
        table=((12, 8), (6, 14)),
    ),
    Prototype(
        "Blend with a price constraint",
        "A plant must prepare 12 litres of a 7% mixture using 3% and 9% stocks. Volumes add. The stocks cost 2 and 5 dollars per litre respectively. Find litres of strong stock and the resulting ingredient cost.",
        """
Domain strong = [0, 12]
Given weak = 12 - strong
Given amount = (3*weak + 9*strong)/100
Find litres = root(amount-12*7/100, strong) [2 marks]
Given cost = 2*weak + 5*strong
Find dollars = value(cost, strong, litres) [1 mark]
""",
        (s.Integer(8), s.Integer(48)),
        "Relative to the weaker stock, each litre of stronger stock adds 6 percentage points. The needed increase is 4 across 12 litres, so use 8 strong and 4 weak.",
        (
            "Set the solute balance using the volume constraint.",
            "Evaluate the total with both prices.",
        ),
        "Reduce two physical quantities via conservation, then transfer the solution to a second relationship.",
    ),
    Prototype(
        "Trial at twice the clock rate",
        "A lab measures the primary response A in centimetres against its original clock in seconds. On a new clock, a reading of z corresponds to original time 2z. Find the new peak time and transformed local rate at 1 second.",
        """
Domain t = [0, 6]
Domain z = [0, 3]
Figure: graph t | second | centimetre
Given transformed = compose(TraceA, t, 2*z, z)
Find peakTime = maximiser(transformed, z) [2 marks]
Find speed = rate(transformed, z, 1) [2 marks]
""",
        (s.Rational(3, 2), s.Integer(2)),
        "The response on the original clock is 3t − t²/2. The new rule is 6z − 2z². Its derivative vanishes at 3/2, and has value 2 cm/s at z=1.",
        (
            "Map the original peak to the new valid time domain.",
            "Use the transformed derivative, including the clock factor.",
        ),
        "Use the inverse coordinate map and contrast peak location with change of gradient.",
        Graph(
            (0, 6),
            (0, 12),
            ("second", "centimetre"),
            (Trace("A", ((0, 6, (0, 6, 6, 0)),)),),
        ),
    ),
    Prototype(
        "Coating calibration",
        "The deposit thickness in micrometres depends on a calibration parameter and elapsed minutes. At minute 2 the measured thickness is 9 micrometres. Infer the setting and the later rate of deposition.",
        """
Domain setting = [0, 10]
Domain t = [0, 5]
Given rule = 1 + setting*t + t^2
Given observed = value(rule, t, 2)
Find calibration = root(observed-9, setting) [2 marks]
Given fitted = 1 + calibration*t + t^2
Find laterRate = rate(fitted, t, 3) [2 marks]
""",
        (s.Integer(2), s.Integer(8)),
        "At minute 2 the thickness is 5 plus twice the parameter. The fitted instantaneous rate at minute 3 is the parameter plus 6.",
        (
            "Use the observation to solve the parameter within its admissible range.",
            "Compute the derivative of the fitted rule.",
        ),
        "Infer an unknown parameter from a measurement, then transfer to a different target.",
    ),
    Prototype(
        "Ramp and plateau",
        "A batch feeder ramps to a stable feed rate as shown in A. The horizontal axis is minutes and the vertical axis is kilograms per minute. Find the mass delivered over the run and the instantaneous rate of change of the feed rate at minute four.",
        """
Domain t = [0, 6]
Figure: graph t | minute | kilogram/minute
Find delivered = integral(TraceA, t, 0, 6) [2 marks]
Find rateChange = rate(TraceA, t, 4) [2 marks]
""",
        (s.Integer(27), s.Integer(0)),
        "The rising triangle contributes 9 kg; the plateau rectangle contributes 18 kg. On the interior of the second segment the feed rate is constant.",
        (
            "Split by the printed knot and accumulate both areas.",
            "Differentiate locally on the plateau rather than using the whole-run average.",
        ),
        "Combine accumulation across pieces with a local derivative on the active piece.",
        Graph(
            (0, 6),
            (0, 12),
            ("minute", "kilogram/minute"),
            (Trace("A", ((0, 3, (0, 2, 4, 6)), (3, 6, (6, 6, 6, 6)))),),
        ),
    ),
)
