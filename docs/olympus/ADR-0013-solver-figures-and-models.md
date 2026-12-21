# ADR-0013 — Independent solver: figures, multi-step models, hardened adjudication

Status: accepted for development · Production: HOLD · Local only; no external model calls

## 1. What changed

### Figures — `solver/figure.py`

The figure is read from the drawing commands the student's PDF is rendered from:

- **Axis calibration:** tick marks paired with their numeric labels. Tick-less dot plots use the labels
  themselves.
- **Contents mapped into graph units:** curves (thick polylines), marked points and shaded regions.
- **Fitting a rule to a curve:** the fit is accepted only when the text names the family (affine;
  parabola, optionally "vertex on the vertical axis"). The rational fit must pass through every drawn
  point; otherwise the solver abstains. A parabola is never accepted as a line.

### Task families — `solver/tasks.py`

The solver sees only the student's view. It abstains when it recognises a task but cannot finish it.

| family | reads | answers |
|---|---|---|
| graph rule | figure + family named in the text | `F(x)=…`, `y=…` and its coefficients |
| area on a curve | vertices + curve + shaded sheet | `A(x)`, the non-degenerate domain, the attained maximum, maxima under "at least ⅔ of the width" |
| accumulation | initial amount, net rate, horizon | `E(t)`, its maximum and average, first fill, the piecewise rule with capacity, the smallest load preventing discard (+ never-empties check) |
| rate along a path | `x=g(t)` for `0<=t<=T` with `F` known | greatest \|rate of change\| in terms of T; T from a total; equal-rate time vs uniform motion; a changed exponent with an at-least/at-most mean |
| probability | density / binomial statements | conditional Pr(X>a+b \| X>a), E(min of two), the "identical delays" comparison, Pr(X⋚c), binomial conditional |
| discrete maps | dot plots of f, g on S | solution sets of compositions; the input common to all of them |
| kinematics | v(t), domain, start position | rest times, signed displacements between rests, number of returns |
| staged rates | "at r per minute for d, then …" | weighted mean; a part that changes a stage in a way it cannot read → abstain |
| thresholds | an at-least level on a periodic model | safe interval; largest systematic overestimate keeping a window of a stated fraction of the period (checked by re-solving) |
| other | the defined functions | evaluate, differentiate each defined function, horizontal asymptote |

### Adjudication hardening — `solver/adjudicate.py`

An adversarial sweep corrupted every agreeing key: changed digits, flipped signs, dropped elements.
Across three real papers it produced 26 false agreements in 414 mutants. All four causes are fixed,
and the sweep now gives **0 / 404**.

1. **Ignored labels.** A key labelled with the wrong event or function (`Pr(X=2)` for a part asking
   `Pr(X=1)`, `u_3'` for `u_2'`) is now `key_rejected`.
2. **Ignored working.** A key whose own working does not hold (`(2/16)/(1/4)=1/4`) is now
   `key_rejected`.
3. **Incomplete keys.** A key giving fewer of the unknowns than the part determines (`A=1/3` where A
   and B are asked; `a=-1/3` for "the equation") is now `key_incomplete`.
4. **Working components.** Results now mark their primary components. Working components, such as
   where a maximum occurs, are never compared with the key.

Math-Verify now receives both sides as standard LaTeX produced from the same reading. It had been
given raw typst (implicit products, `cos^3 (x)`) and was "disagreeing" with equal expressions. Unit
tests check it still disagrees on unequal ones. Derivatives of unspecified functions are recorded as
`out_of_scope` for it.

### Teacher review

`adjudication.teacher_review` lists every conflict, rejected key and incomplete key with the
solver's suggestion. A suggestion is never applied automatically.

## 2. Measurements (written parts, 100 marks per paper)

| paper | solved before | solved now | agree with key now | to teacher |
|---|---|---|---|---|
| seed 402 (acceptance exam) | 23 | 98 | 93 | B1a key incomplete, B4e key wrong |
| seed 401 | — | 98 | 93 | same two |
| seed 5549 (bank) | — | 98 | 93 | same two |

Every paper also has I5c (2 marks): an argument with no key, left to the teacher.

Seed-402 exam (120 marks):

| measure | before | now |
|---|---|---|
| trusted marks | 95 | **113** |
| S1 cannot-auto-grade marks | 23 | **6** |

Acceptance: 38/38.

The 20 multiple-choice marks are graded against their MC keys. **They are not independently solved
yet**, so independent solving covers 98 of 120 marks, and 93 of 120 are independently confirmed.

## 3. Real defects found in the paper generator (`pie/olympus/longform.py`)

The importer takes an author's stated result to be the last formula of the last marking criterion.

| part | what the template's last formula was | fix |
|---|---|---|
| B4e (storage) | the never-empties check `24-12p`, not the smallest load `p=b(1-1/sqrt(2))` | answer moved last |
| B1a (parabola) | `a=-h/w²` alone, while the part asks for the equation | the full equation is stated last |

Papers already generated keep their old keys; for those, adjudication sends both parts to the teacher.

The live acceptance run regenerated seed 402 with the fixed templates (`studio-unified/api-a89fd9b3…`). It
gave 44 of 44 written parts agreeing, an empty teacher-review list and **118/120 trusted marks**; the
only untrusted part is I5c, an argument with no key. The strong student had 1 cannot-auto-grade mark.
Acceptance passed 38/38 with real generation in 201.5 s.

## 4. Honest limits

- **Narrow wording.** Each family recognises the phrasing the OLYMPUS generator uses. The three papers
  share templates, so 93/100 on each shows generality across seeds, not across authors. New wording
  means abstention, not a guess.
- **Still not covered:**
  - multiple-choice items;
  - written arguments (I5c);
  - any figure family other than lines, parabolas and dot plots.
- **Simulated acceptance.** Student answers and teacher review in the acceptance run are still
  simulated. The 38/38 is a pipeline check, not evidence of teaching quality.
