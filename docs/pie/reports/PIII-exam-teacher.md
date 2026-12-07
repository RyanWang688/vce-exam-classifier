# Athena Methods research paper · Teacher copy

Original research prototype. External acceptance BLOCKED. Production HOLD.

Reading time 15 min. Writing time 60 min. Total 40 marks. Technology-free. Show your working.

## Question 1 · 1 marks

```text
Let f(x) = (x+0)^2+6.
Domain of x: all real numbers.
Evaluate f at x = 1.
```

**Curriculum** · Functions and graphs, function-value.

**Demand estimate** · 1/10, plan 2 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `471578afd6bdda3cdf7e9cef16c311201ebc8e913688b2751731f32fc4a144b1`.

**Answer** · `7`.

- **substitute** · Substitute the visible input into f. Result `7`. Student lines 1, 3.

**Marking**

- A · Give the complete correct result.

## Question 2 · 3 marks

```text
Let f(x) = (x-3)^2+5.
Domain of x: [1, 6].
Find the range of f on its stated domain.
```

**Curriculum** · Functions and graphs, function-range.

**Demand estimate** · 4/10, plan 5 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `9fd085b6779587d3afc8a854aaa1a91973775bd7ffb033b58a33b557df53cf55`.

**Answer** · `Interval(5, 14)`.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x - 6`. Student lines 1.
- **stationary** · Locate every interior zero of the gradient. Result `{3}`. Student lines 1, 2.
- **endpoints** · Compare the outputs at both endpoints and all interior stationary inputs. Result `[9, 5, 14]`. Student lines 1, 2.

**Marking**

- M · Differentiate the displayed polynomial.
- M · Locate every interior zero of the gradient.
- A · Give the complete correct result.

## Question 3 · 2 marks

```text
Let f(x) = (x+0)^2+4.
Domain of x: all real numbers.
Find the axis of symmetry of the graph of f.
```

**Curriculum** · Functions and graphs, quadratic-vertex.

**Demand estimate** · 2/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `a6dbbf87ea66d96defd388df3dd0dba87de6508fd9d7da33f840059a8928e201`.

**Answer** · `0`.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x`. Student lines 1.
- **symmetry** · The quadratic is symmetric about its stationary input. Result `0`. Student lines 1.

**Marking**

- M · Differentiate the displayed polynomial.
- A · Give the complete correct result.

## Question 4 · 2 marks

```text
Let f(x) = x^2+4*x+3.
Domain of x: all real numbers.
Factor f(x) into linear factors over the reals.
```

**Curriculum** · Algebra, factor-polynomial.

**Demand estimate** · 2/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `1d13cfa8dd437f461b0e7323a66bed7b2d7cb93058a33c16fd7c955f3eaf3e80`.

**Answer** · `(x + 1)*(x + 3)`.

- **roots** · Find both polynomial zeros. Result `{-3, -1}`. Student lines 1, 2.
- **factor** · Use the factor theorem and preserve the leading coefficient. Result `(x + 1)*(x + 3)`. Student lines 1, 3.

**Marking**

- M · Find both polynomial zeros.
- A · Give the complete correct result.

## Question 5 · 2 marks

```text
Let f(x) = (x-1)^2+6.
Domain of x: all real numbers.
Find the real value of k for which f(x) = k has exactly one real solution.
```

**Curriculum** · Algebra, parameter-case.

**Demand estimate** · 4/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `ba6dbd0aed122fb7a5320edee3d728d5f2da578bee0963b22ef6d5ad23ccbe46`.

**Answer** · `6`.

- **vertex** · Find the unique vertex input. Result `1`. Student lines 1.
- **discriminant-boundary** · A horizontal line touches the parabola only at the vertex value. Result `6`. Student lines 1, 3.

**Marking**

- M · Find the unique vertex input.
- A · Give the complete correct result.

## Question 6 · 2 marks

```text
Let f(x) = (x+2)^2+5.
Domain of x: all real numbers.
Translate the graph of f by (2, -3). Where does the point with original x = 1 move?
```

**Curriculum** · Algebra, graph-translate.

**Demand estimate** · 2/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `20b0c2850db14c0ed5c14773fb5c1a3b59bd12031161c79649705e6c0e70078e`.

**Answer** · `3; 11`.

- **source-point** · Read the original height from the rule. Result `14`. Student lines 1, 3.
- **transform** · Add the translation vector to the original coordinates. Result `(3, 11)`. Student lines 3.

**Marking**

- M · Read the original height from the rule.
- A · Give the complete correct result.

## Question 7 · 2 marks

```text
Let f(x) = 2*x+0.
Domain of x: all real numbers.
Let g(x) = -1*x+6.
Find the intersection of the two lines. Give (x, y).
```

**Curriculum** · Algebra, linear-system.

**Demand estimate** · 3/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `3c9779f55007eaf95382e0d4e76663e2b8142ef718d018b4d40cad74573a0de2`.

**Answer** · `2; 4`.

- **eliminate** · Equate the two expressions and solve for the common input. Result `2`. Student lines 1, 2, 3.
- **substitute** · Substitute the common input to find its height. Result `4`. Student lines 1.

**Marking**

- M · Equate the two expressions and solve for the common input.
- A · Give the complete correct result.

## Question 8 · 2 marks

```text
Let f(x) = (x+1)^2+3.
Domain of x: all real numbers.
Let g(x) = 2*x+2.
Find the derivative of f(x)g(x).
```

**Curriculum** · Calculus, product-rule.

**Demand estimate** · 2/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `a3ffb67bbc5ad7fbe5eea009b92fe0510e6ac36e60a8fc53215b4e009a2e3751`.

**Answer** · `6*x**2 + 12*x + 12`.

- **expand** · Expand the product before differentiating term by term. Result `2*x**3 + 6*x**2 + 12*x + 8`. Student lines 1, 3.
- **differentiate** · Differentiate the expanded polynomial. Result `6*x**2 + 12*x + 12`. Student lines 4.

**Marking**

- M · Show a valid differentiation method.
- A · Give the correct derivative.

## Question 9 · 3 marks

```text
Let f(x) = 3*(x+0).
Domain of x: [-2, 6].
Find the geometric area between f and the x-axis over the stated domain.
```

**Curriculum** · Calculus, area-between.

**Demand estimate** · 6/10, plan 5 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `12ee0afe09a85b5fe7afb9143306379ee03927f06ef5bdb0ce99f74ffede5dc8`.

**Answer** · `60`.

- **antiderivative** · Integrate each polynomial term. Result `3*x**2/2`. Student lines 1.
- **partition** · Split the interval at all interior zeros. Result `[-2, 0, 6]`. Student lines 1, 2.
- **accumulate** · Evaluate the required accumulation. Result `60`. Student lines 2, 3.

**Marking**

- M · Find a valid antiderivative.
- M · Split at all interior zeros.
- A · Add the magnitudes to obtain the geometric area.

## Question 10 · 3 marks

```text
Let f(x) = 1*(x+3).
Domain of x: [-5, 1].
Find the average value of f over the stated domain.
```

**Curriculum** · Calculus, definite-integral.

**Demand estimate** · 3/10, plan 5 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `719366f0e91b5cb39adfc312d44bda5c22367883bbba37018cbc7bff71377994`.

**Answer** · `1`.

- **antiderivative** · Integrate each polynomial term. Result `x**2/2 + 3*x`. Student lines 1.
- **normalise** · Divide the signed integral by the interval length. Result `1`. Student lines 2, 3.
- **accumulate** · Evaluate the required accumulation. Result `1`. Student lines 2, 3.

**Marking**

- M · Integrate each polynomial term.
- M · Divide the signed integral by the interval length.
- A · Give the complete correct result.

## Question 11 · 3 marks

```text
Let f(x) = 4*x+1.
Domain of x: all real numbers.
Find F(x) given F'(x) = f(x) and F(0) = 5.
```

**Curriculum** · Calculus, initial-value.

**Demand estimate** · 4/10, plan 4 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `e8e5a66391bb7e5e5abac0186a03d316d032997fc0a4fa46db6b23b5c2354a57`.

**Answer** · `2*x**2 + x + 5`.

- **antiderivative** · Integrate each polynomial term. Result `2*x**2 + x`. Student lines 1.
- **initial-condition** · Find the additive constant using F(0). Result `5`. Student lines 3.
- **recover** · Add the calculated constant. Result `2*x**2 + x + 5`. Student lines 3.

**Marking**

- M · Integrate each polynomial term.
- M · Find the additive constant using F(0).
- A · Give the complete correct result.

## Question 12 · 3 marks

```text
Let f(x) = 3*x^2+4.
Domain of x: [0, 8].
Input unit: h. Output unit: L.
Find the instantaneous rate at x = 4. Give your answer in L/h.
```

**Curriculum** · Calculus, tangent-rate.

**Demand estimate** · 4/10, plan 4 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `54c8f9cd370f5e3d84941ca0deded40eab26f1eeddcbb555ca008eb43b1bf1d6`.

**Answer** · `24`.

- **differentiate** · Differentiate the displayed polynomial. Result `6*x`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `24`. Student lines 4.
- **units** · Express the derivative in output units per input unit. Result `L/h`. Student lines 3, 4.

**Marking**

- M · Differentiate the displayed polynomial.
- M · Evaluate the derivative at the stated input.
- A · Give the complete correct result.

## Question 13 · 3 marks

```text
Let f(x) = (x-2)^2+3.
Domain of x: all real numbers.
(a) Find the gradient of f at x = 3.
(b) Using the gradient from part (a), find the y-intercept of that tangent.
```

**Curriculum** · Calculus, tangent-line.

**Demand estimate** · 4/10, plan 4 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `e34f8d0d95efb2b8da3f2ec3c5b4330f17a5b66dc4479fc60de614807d88ac9f`.

**Answer** · `2; -2`.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x - 4`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `2`. Student lines 3, 4.
- **tangent-intercept** · Use the visible point and its gradient in y = mx + c. Result `-2`. Student lines 1, 3, 4.

**Marking**

- M · Show a valid differentiation method.
- A · Give the correct gradient.
- A · Compute the intercept from the point and gradient. Follow-through applies.

## Question 14 · 3 marks

```text
X counts successes in 5 independent trials. Each has success probability 4/5.
Find P(X >= 5).
```

**Curriculum** · Probability and statistics, binomial-event.

**Demand estimate** · 3/10, plan 4 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `3c8d2d53b67069a0901314e603fa1c7335046c676583af2cdc942d9bffcdd534`.

**Answer** · `1024/3125`.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(1, 3125), Fraction(4, 625), Fraction(32, 625), Fraction(128, 625), Fraction(256, 625), Fraction(1024, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `1024/3125`. Student lines 1, 2.

**Marking**

- M · Identify the binomial parameters from the model.
- M · Include every count that meets the event.
- A · Give the correct exact probability.

## Question 15 · 2 marks

```text
X counts successes in 5 independent trials. Each has success probability 3/5.
Find the expected value of X.
```

**Curriculum** · Probability and statistics, discrete-mean.

**Demand estimate** · 3/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `f23a76e9b9806255be535bb876938c7878ee0fd597e5bf6f73a3b85a9389ca27`.

**Answer** · `3`.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(32, 3125), Fraction(48, 625), Fraction(144, 625), Fraction(216, 625), Fraction(162, 625), Fraction(243, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `3`. Student lines 1, 2.

**Marking**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## Question 16 · 2 marks

```text
X counts successes in 5 independent trials. Each has success probability 4/5.
Find the variance of X.
```

**Curriculum** · Probability and statistics, discrete-mean.

**Demand estimate** · 3/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `b8083ffcf2bf07c4a390721b400821f697d9c52f57ee321ef0d74f31377ce247`.

**Answer** · `4/5`.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(1, 3125), Fraction(4, 625), Fraction(32, 625), Fraction(128, 625), Fraction(256, 625), Fraction(1024, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `4/5`. Student lines 1, 2.

**Marking**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## Question 17 · 2 marks

```text
X counts successes in 5 independent trials. Each has success probability 2/5.
Find P(X >= 3 given X >= 1).
```

**Curriculum** · Probability and statistics, conditional-event.

**Demand estimate** · 5/10, plan 3 min. PROVISIONAL.

**Verification** · MATH_VERIFIED, SHA-256 `2efd1e1ddf19ee0deea3916b5c43d1ff92e5efadbb1e1bacec581a7369772d8a`.

**Answer** · `496/1441`.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(243, 3125), Fraction(162, 625), Fraction(216, 625), Fraction(144, 625), Fraction(48, 625), Fraction(32, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `496/1441`. Student lines 1, 2.

**Marking**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## Blueprint and quality checks

- Functions and graphs · 6 marks.
- Algebra · 8 marks.
- Calculus · 17 marks.
- Probability and statistics · 9 marks.
- Provisional difficulty distribution · {1: 1, 2: 4, 3: 5, 4: 5, 5: 1, 6: 1}.
- Planned writing allocation · 60 min, pending teacher timing.
- Marks by curriculum area · pass.
- Total marks · pass.
- Technology policy · pass.
- Distinct mathematical structures · pass.
- Distinct frozen student copies · pass.
- Minimum extended responses · pass.
- Minimum provisional difficulty levels · pass.
- Writing time allocated within estimated bands · pass.
- Local controlled student-copy verification · pass.
- All items constructed locally. Historical or cross-corpus similarity has not been evaluated.
- Teaching and official examination suitability await external review.
