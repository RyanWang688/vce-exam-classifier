# Track 1 — VCE Mathematical Methods Closed-Loop Assessment Sample
**Live ATHENA vce_pie + Draft Bank -> NEXUS Verification & 10-Dim Revision Loop**

- **Questions**: 4 | **Total Marks**: 14 marks | **Recommended Time**: 42.0 minutes
- **Closed-Loop Quality Gate**: `0/4` publishable before revision -> **`4/4` publishable after revision** (Mean 10-Dim Teacher Score: `3.67` -> **`4.45/5.0`**)

---

## Part A — Student Examination / Practice Paper

### Question 1 (3 marks) — *[VCE Year 12 Mathematical Methods · vce_formal_exam]*

Consider $f: R \to R,\ f(x) = x^2 - 6x + 5$ (ATHENA `expanded-quadratic/factor` + `shifted-square/parameter`).

- **(a)** *[1 marks]* Express $f(x)$ in linear factor form over $R$.
- **(b)** *[2 marks]* Hence find the exact real value of $k$ for which $f(x) = k$ has a unique real solution.

### Question 2 (4 marks) — *[VCE Year 12 Mathematical Methods · vce_formal_exam]*

A continuous random variable $X$ has probability density function $f(x) = k x^2$ for $0 \le x \le 2$, and $0$ elsewhere.

- **(a)** *[2 marks]* Show that $k = \frac{3}{8}$.
- **(b)** *[2 marks]* Find $\mathrm{E}(X)$ and $\Pr(X > 1)$.

### Question 3 (1 marks) — *[VCE Year 12 Mathematical Methods · vce_formal_exam]*

The maximal real domain of $g(x) = \ln(9 - x^2)$ is:


  - A. $(-3, 3)$
  - B. $[-3, 3]$
  - C. $(-\infty, -3) \cup (3, \infty)$
  - D. $(3, \infty)$
  - E. $R \setminus \{-3, 3\}$

### Question 4 (6 marks) — *[VCE Year 12 Mathematical Methods · high_discrimination_challenge]*

A rectangle is inscribed with its base along the $x$-axis and upper vertices $(x, y)$ on the parabola $y = 4 - x^2$, where $0 < x < 2$.

- **(a)** *[2 marks]* Express the area $A(x)$ of the rectangle in terms of $x$.
- **(b)** *[4 marks]* Find the exact value of $x$ that maximises $A(x)$, and verify that this value gives a maximum.

---

## Part B — Teacher Marking Guide, Misconception Notes & Intrinsic Difficulty Profile

### Question 1 Teacher Notes (`MM-Q1-ATHENA-LIVE`, Origin: `ATHENA-vce_pie (expanded-quadratic/factor)`)
- **Intrinsic Facility Forecast**: `68.4%` (Tier `2/5`, `easy`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `10.0 min`)
- **Prerequisite Skills**: factorising_quadratic, solving_quadratic_equations
- **Marking Criteria**:
  - (a) A1: $(x - 5)(x - 1)$.
  - (b) M1: Complete the square $(x - 3)^2 - 4 = k$; A1: Unique solution at turning point $k = -4$.
- **Worked Solution Summary**: $f(x) = (x - 5)(x - 1) = (x - 3)^2 - 4$, so $k = -4$.
- **Common Student Mistakes to Watch**: Reporting $x = 3$ instead of $k = -4$; Sign error when completing the square

### Question 2 Teacher Notes (`MM-Q2-PDF-TRAP`, Origin: `ATHENA-Draft-Bank (Initial Defect Caught -> Revised)`)
- **Intrinsic Facility Forecast**: `61.7%` (Tier `3/5`, `medium`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `15.0 min`)
- **Prerequisite Skills**: integration_of_polynomials, expected_value_of_continuous_distribution
- **Marking Criteria**:
  - M1: Equate $\int_0^2 k x^2 \, dx = 1$.
  - A1: Integrate correctly to obtain $k \cdot \frac{8}{3} = 1 \implies k = \frac{3}{8}$.
  - A1: $\mathrm{E}(X) = \int_0^2 \frac{3}{8} x^3 \, dx = \frac{3}{2}$.
  - A1: $\Pr(X > 1) = 1 - \frac{3}{8}\cdot\frac{1}{3} = \frac{7}{8}$.
- **Worked Solution Summary**: $k = 3/8$, $\mathrm{E}(X) = 3/2$, $\Pr(X > 1) = 7/8$.
- **Common Student Mistakes to Watch**: Forgetting to truncate unbounded support before normalizing; Integrating $f(x)$ instead of $x f(x)$ for $\mathrm{E}(X)$

### Question 3 Teacher Notes (`MM-Q3-LOG-DOMAIN`, Origin: `ATHENA-Draft-Bank (Bad Distractor -> Revised)`)
- **Intrinsic Facility Forecast**: `69.4%` (Tier `2/5`, `easy`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `2.0 min`)
- **Prerequisite Skills**: domain_of_a_function, solving_quadratic_inequalities
- **Marking Criteria**:
  - 1 mark for selecting A: $9 - x^2 > 0 \iff -3 < x < 3$.
- **Worked Solution Summary**: Option A $(-3, 3)$ cleanly excludes endpoints where $9-x^2 = 0$; Options B–E capture bracket/sign-flip misconceptions.
- **Common Student Mistakes to Watch**: Including endpoints $[-3, 3]$; Reversing inequality direction when solving $9 - x^2 > 0$

### Question 4 Teacher Notes (`MM-Q4-OPTIMISATION`, Origin: `ATHENA-Draft-Bank (Unscaffolded 10m -> Scaffolded 6m)`)
- **Intrinsic Facility Forecast**: `59.9%` (Tier `3/5`, `medium`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `15.0 min`)
- **Prerequisite Skills**: calculus-differentiation, geometry-areas
- **Marking Criteria**:
  - (a) M1+A1: Width $= 2x$, height $= 4-x^2 \implies A(x) = 2x(4-x^2) = 8x - 2x^3$ for $0 < x < 2$.
  - (b) M1: $A'(x) = 8 - 6x^2 = 0$; A1: $x = \frac{2}{\sqrt{3}} \in (0, 2)$; A1: $A''(x) = -12x < 0$ confirms maximum; A1: Max area $= \frac{32}{3\sqrt{3}}$.
- **Worked Solution Summary**: $A(x)=8x-2x^3$; $x = 2/\sqrt{3}$; $A_{\max} = \frac{32}{3\sqrt{3}}$.
- **Common Student Mistakes to Watch**: Using width $x$ instead of symmetric $2x$; Omitting justification that stationary point is a maximum

---

## Part C — Closed-Loop ATHENA <-> NEXUS Verification & Revision Audit Log

| # | Draft ID | Origin | Before Verdict (Score) | After Verdict (Score) | Delta | Math Status | Defects Caught & Resolved |
|---:|---|---|---:|---:|---:|---|---|
| 1 | `MM-Q1-ATHENA-LIVE` | `ATHENA-vce_pie (expanded-quadratic/factor)` | `revision_required` (`3.70`) | **`publishable` (`4.55`)** | `+0.85` | `cas_solvable_verified` | lack of scaffolding; low cognitive demand |
| 2 | `MM-Q2-PDF-TRAP` | `ATHENA-Draft-Bank (Initial Defect Caught -> Revised)` | `rejected_math_defect` (`3.39`) | **`publishable` (`4.60`)** | `+1.21` | `cas_solvable_verified` | Blocking PDF normalization defect: integral of `k x^2` over unbounded support diverges (oo); no finite k normalizes total probability to 1.; Disproportionate mark allocation: 4 marks assigned to a single-step routine calculation. |
| 3 | `MM-Q3-LOG-DOMAIN` | `ATHENA-Draft-Bank (Bad Distractor -> Revised)` | `rejected_pedagogical_defect` (`3.52`) | **`publishable` (`4.10`)** | `+0.58` | `cas_solvable_verified` | Duplicate or mathematically identical MC distractors detected.; Low-quality filler distractor ('none/all of the above' or non-mathematical option) lacks diagnostic misconception value. |
| 4 | `MM-Q4-OPTIMISATION` | `ATHENA-Draft-Bank (Unscaffolded 10m -> Scaffolded 6m)` | `rejected_pedagogical_defect` (`4.05`) | **`publishable` (`4.55`)** | `+0.50` | `cas_solvable_verified` | Missing instructional scaffolding: 10-mark multi-stage problem offers zero intermediate sub-parts.; Lack of clear scaffolding for multi-step tasks |
