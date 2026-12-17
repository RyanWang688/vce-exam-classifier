# Track 2 — VCE Specialist Mathematics Closed-Loop Assessment Sample
**Complex Numbers, Vectors & Differential Equations Audited for Formal VCE Assessment**

- **Questions**: 3 | **Total Marks**: 10 marks | **Recommended Time**: 27.0 minutes
- **Closed-Loop Quality Gate**: `1/3` publishable before revision -> **`3/3` publishable after revision** (Mean 10-Dim Teacher Score: `4.02` -> **`4.55/5.0`**)

---

## Part A — Student Examination / Practice Paper

### Question 1 (1 marks) — *[VCE Year 12 Specialist Mathematics · vce_formal_exam]*

The principal argument $\mathrm{Arg}(-1 + i\sqrt{3})$ equals:


  - A. $\frac{2\pi}{3}$
  - B. $\frac{\pi}{3}$
  - C. $-\frac{\pi}{3}$
  - D. $-\frac{2\pi}{3}$
  - E. $\frac{5\pi}{6}$

### Question 2 (4 marks) — *[VCE Year 12 Specialist Mathematics · integrated_application]*

Let $\mathbf{a} = 2\mathbf{i} - \mathbf{j} + 2\mathbf{k}$ and $\mathbf{b} = \mathbf{i} + 2\mathbf{j} - 2\mathbf{k}$.

- **(a)** *[2 marks]* Calculate the scalar product $\mathbf{a} \cdot \mathbf{b}$ and hence state the geometric relationship between $\mathbf{a}$ and $\mathbf{b}$?
- **(b)** *[2 marks]* Find a unit vector parallel to $\mathbf{a}$.

### Question 3 (5 marks) — *[VCE Year 12 Specialist Mathematics · high_discrimination_challenge]*

Solve the differential equation $\frac{dy}{dx} = 2x(y - 1)$ given $y(0) = 3$.

- **(a)** *[3 marks]* Separate variables and find the general implicit solution for $y > 1$.
- **(b)** *[2 marks]* Use $y(0) = 3$ to express $y$ explicitly as a function of $x$.

---

## Part B — Teacher Marking Guide, Misconception Notes & Intrinsic Difficulty Profile

### Question 1 Teacher Notes (`SM-Q1-COMPLEX`, Origin: `ATHENA-Specialist-Draft (Duplicate Option Trap -> Revised)`)
- **Intrinsic Facility Forecast**: `70.8%` (Tier `2/5`, `easy`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `2.0 min`)
- **Prerequisite Skills**: complex_numbers_polar_form, arguments_of_complex_numbers
- **Marking Criteria**:
  - 1 mark for A: Quadrant II point $(-1, \sqrt{3})$ gives $\pi - \pi/3 = 2\pi/3$.
- **Worked Solution Summary**: $\tan^{-1}(-\sqrt{3}) = -\pi/3$ in QIV, so in QII $\mathrm{Arg}(z) = 2\pi/3$ (Option A).
- **Common Student Mistakes to Watch**: Reporting raw $\arctan(-\sqrt{3}) = -\pi/3$ without quadrant adjustment

### Question 2 Teacher Notes (`SM-Q2-VECTORS`, Origin: `ATHENA-Specialist-Draft (Clean)`)
- **Intrinsic Facility Forecast**: `70.5%` (Tier `2/5`, `easy`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `10.0 min`)
- **Prerequisite Skills**: vector_operations, dot_product
- **Marking Criteria**:
  - (a) M1: $2(1) + (-1)(2) + 2(-2) = -4$; A1: Non-zero negative dot product shows vectors meet at an obtuse angle.
  - (b) M1: $|\mathbf{a}| = \sqrt{4+1+4} = 3$; A1: $\hat{\mathbf{a}} = \frac{1}{3}(2\mathbf{i}-\mathbf{j}+2\mathbf{k})$.
- **Worked Solution Summary**: $\mathbf{a}\cdot\mathbf{b}=-4$ (obtuse); $\hat{\mathbf{a}} = \frac{2}{3}\mathbf{i} - \frac{1}{3}\mathbf{j} + \frac{2}{3}\mathbf{k}$.
- **Common Student Mistakes to Watch**: Sign error computing dot product components; Omitting division by magnitude 3 for unit vector

### Question 3 Teacher Notes (`SM-Q3-ODE`, Origin: `ATHENA-Specialist-Draft (Under-Marked 2m/4parts -> Rebalanced 5m)`)
- **Intrinsic Facility Forecast**: `64.2%` (Tier `2/5`, `medium`, Thinking=`3.0/5`, Computation=`2.0/5`, Est. `15.0 min`)
- **Prerequisite Skills**: separation_of_variables, solving_first_order_ode
- **Marking Criteria**:
  - (a) M1: $\int \frac{1}{y-1}\,dy = \int 2x\,dx$; A1: $\ln(y-1) = x^2 + c$; A1: $y - 1 = A e^{x^2}$.
  - (b) M1: $3 - 1 = A e^0 \implies A = 2$; A1: $y = 1 + 2 e^{x^2}$.
- **Worked Solution Summary**: $y = 1 + 2e^{x^2}$.
- **Common Student Mistakes to Watch**: Adding $+c$ after exponentiating ($y = 1 + e^{x^2} + c$); Dropping constant factor 2 in $\int 2x dx$

---

## Part C — Closed-Loop ATHENA <-> NEXUS Verification & Revision Audit Log

| # | Draft ID | Origin | Before Verdict (Score) | After Verdict (Score) | Delta | Math Status | Defects Caught & Resolved |
|---:|---|---|---:|---:|---:|---|---|
| 1 | `SM-Q1-COMPLEX` | `ATHENA-Specialist-Draft (Duplicate Option Trap -> Revised)` | `rejected_pedagogical_defect` (`3.50`) | **`publishable` (`4.40`)** | `+0.90` | `cas_solvable_verified` | Duplicate or mathematically identical MC distractors detected.; Duplicate options A and B |
| 2 | `SM-Q2-VECTORS` | `ATHENA-Specialist-Draft (Clean)` | `publishable` (`4.60`) | **`publishable` (`4.60`)** | `+0.00` | `cas_solvable_verified` | Missing scaffolding for part (b) for students who may struggle with unit vectors; Lack of authentic context in word problems |
| 3 | `SM-Q3-ODE` | `ATHENA-Specialist-Draft (Under-Marked 2m/4parts -> Rebalanced 5m)` | `rejected_pedagogical_defect` (`3.95`) | **`publishable` (`4.65`)** | `+0.70` | `cas_solvable_verified` | Under-allocated marks: 2 total marks across 4 parts (< 1 mark/part).; Missing mark allocation for parts (a) and (b) |
