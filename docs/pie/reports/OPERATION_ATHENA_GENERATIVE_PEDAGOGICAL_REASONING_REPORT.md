# Operation Athena P-III · 教学推理与独立考试研究

| 能力 | 初始基线 | 最新实测 | 提升 | 状态 |
|---|---:|---:|---:|---|
| 活跃命题目标 | 3 | 25 | +22 | VERIFIED（受控范围） |
| 学生题面复算 | 0 | 128/128 | +128 | VERIFIED（受控题面） |
| 抗题面变更 | 未测 | 30/30 阻止通过 | 新冻结批次 | VERIFIED |
| 官方学习内容索引 | 无分母 | 284/284 | 新建 | VERIFIED（定位覆盖） |
| 课程微技能 / 关系 | 6 / 3 | 67 / 133 | +61 / +130 | PROVISIONAL（教学复核） |
| 可执行评分模拟 | 0 | 64/64 | +64 | VERIFIED（类型化作答） |
| 全请求生产交付 | 0/30 | 0/128 | 0 | HOLD |

## 旧基线、课程与架构

远端及本地起点 `e1a6d56873335156781b408fdee3b08ca786256b`。旧 30 题、6 个微技能和 3 条边保留，旧题复算仍为 30/30。依赖通过已发布 MIE `44367ad` 的 Git 对象加载。缺失 MIE 的严格验收实测以失败退出。Claude 与 Gemini 工作区只读，未读取封存数据。外部付费 API 调用 0。

P-III 图谱将课程定位、教学目标、前置、迁移、操作、误解和评价形式连接。以冻结官方 Study Design 的 284 个坐标为索引分母。67 个技能覆盖部分内容坐标。完整教学和命题覆盖率尚未测出。官方考试规范 v3 核对见 [课程索引报告](PIII-P1-curriculum-index.md)。 [VCAA Study Design](https://www.vcaa.vic.edu.au/curriculum/vce-curriculum/vce-study-designs/mathematical-methods/vce-mathematical-methods) · [VCAA 考试规范](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)

目标、辅助技能和指定认知操作筛选构造，逆向数学参数提供可验证对象，独立轨迹形成解题图。在共同冻结的 26 个严格目标 ID 请求上，旧构造支持 3/26，P-III 支持 25/26。旧 ID `solve-quadratic` 保留在旧入口。组合约束消融用 25 项指定辅技能请求，仅按主目标选取首家族时满足 22/25，加回显式组合约束满足 25/25。此为机制检验，泛化效果尚需独立评价。32 个构造与任务组合保守归并为 27 类。128 个题面均唯一。历史和跨库相似度 NOT RUN。

## 数学证据与失败分母

1. 旧结构化条件复算 30/30。条件来自旧构造器。
2. 新受控题面请求 128，构造 128，理解 128，独立求解 128，精确验证 128。弃权、拒收及生成失败分别为 0/128。全请求受控数学通过率 100%，生产交付 0/128。输入是冻结学生题面，不含构造答案和隐藏约束。
3. 开放自然语言与图表独立求解 BLOCKED。已发布数学分支未提供冻结的 NEXUS 整题接口。不能把受控解析当作开放整题理解。

每次复核都绑定题面指纹和证据行。入口解析检查条件完整性，准入前比较独立提取条件和预期公开条件。独立求解计算数学答案，准入端检查精确代数或集合等价。解题轨迹显式记录有限解集、定义域、端点与模型规则，部分数学步骤可用于评分。自由书写或图示步骤的验证保持 BLOCKED。

A1 的 30 项冻结扰动全部未通过，20 拒收、10 弃权。数值、遗漏、定义域、概率边界、单位及多子题依赖六类均覆盖。数值修改后答案碰巧不变时，条件差异仍被拒收。另测错误构造答案和数学不适定输入。概率识别在收紧标点时出现过 28 个弃权，修正后 28/28 回归。组卷初始 8 分函数配额在去重后无法求解，系统按规则拒绝出卷。研究蓝图调整为 6/8/17/9 分，并保留不可行配额回归。

## 教学判断、研究考试与外部评审

认知估计从独立观察提取 11 个维度，测试覆盖 128 题，实测理论等级为 1–6。六组同目标序列有 3–6 个结构锚点，各组 1/3/5/7/9/10 的完整挑战仍 PARTIAL。 [认知对照](PIII-cognitive-progressions.md)

55 种定义去重的错误机制中，13 种动态产生 54 条数学不等价错误路径。候选误解会触发补救目标和下一题。重复同一题只更新一次观察。64/64 份模拟作答在四种类型化评分家族中符合预定义方法分、准确性分和错误传递规则。真实学生学习效果 NOT RUN，教师难度与评分一致性 BLOCKED。 [盲审协议](PIII-teacher-review-protocol.md) · [盲审题面包](PIII-teacher-blind-pack.md)

原创研究卷为 17 题、40 分、15 分钟阅读和 60 分钟作答，四领域配额、技术条件、结构唯一性、时长分配等 9/9 研究硬约束通过。教师版带答案、评分、课程分布、数学轨迹和难度。正式卷适切性仍为 BLOCKED，包含校准难度、课程覆盖、外部数学和教师质量验收。 [学生版](PIII-exam-student.md) · [教师版](PIII-exam-teacher.md)

## 复现与交付

严格冻结套件 16/16 测试方法通过，跳过 0。原始请求、失败、消融与诊断计数见 [指标 JSON](PIII-metrics.json)。运行方法见 [PIE README](../../../pie/README.md)。P0、P1、P2–P3、P4–P6 对应 `23b0438`、`3ab1686`、`52f6892`、`e875694`，P7–P9 对应引入本报告的提交（`git log -1 --format=%H -- docs/pie/reports/OPERATION_ATHENA_GENERATIVE_PEDAGOGICAL_REASONING_REPORT.md`）。下一验证门槛为外部教师对题面、预估难度与分步评分的评审，以及发布版 NEXUS 兼容性测试。

## 学生题面、教学目标、复算证据及评分实例

## PIII-000

**Construction** · expanded-quadratic/factor.

```text
Let f(x) = x^2+4*x+3.
Domain of x: all real numbers.
Factor f(x) into linear factors over the reals.
```

**Learning goal** · Factor a polynomial to expose its zeros (U1.A.6).

**Combined skills** · algebra-expand.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `1d13cfa8dd437f461b0e7323a66bed7b2d7cb93058a33c16fd7c955f3eaf3e80`.

**Independent answer** · `(x + 1)*(x + 3)`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **roots** · Find both polynomial zeros. Result `{-3, -1}`. Student lines 1, 2.
- **factor** · Use the factor theorem and preserve the leading coefficient. Result `(x + 1)*(x + 3)`. Student lines 1, 3.

**Research marking criteria**

- M · Find both polynomial zeros.
- A · Give the complete correct result.

## PIII-004

**Construction** · shifted-square/parameter.

```text
Let f(x) = (x-1)^2+6.
Domain of x: all real numbers.
Find the real value of k for which f(x) = k has exactly one real solution.
```

**Learning goal** · Determine how root count changes with a parameter (U34.A.5).

**Combined skills** · quadratic-vertex.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `ba6dbd0aed122fb7a5320edee3d728d5f2da578bee0963b22ef6d5ad23ccbe46`.

**Independent answer** · `6`.

**Provisional demand** · level 4, 2 steps, 1–5 minutes.

- **vertex** · Find the unique vertex input. Result `1`. Student lines 1.
- **discriminant-boundary** · A horizontal line touches the parabola only at the vertex value. Result `6`. Student lines 1, 3.

**Research marking criteria**

- M · Find the unique vertex input.
- A · Give the complete correct result.

## PIII-008

**Construction** · shifted-square/translate.

```text
Let f(x) = (x+2)^2+5.
Domain of x: all real numbers.
Translate the graph of f by (2, -3). Where does the point with original x = 1 move?
```

**Learning goal** · Predict the image of a graph under a translation (U1.A.5).

**Combined skills** · function-value.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `20b0c2850db14c0ed5c14773fb5c1a3b59bd12031161c79649705e6c0e70078e`.

**Independent answer** · `3; 11`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **source-point** · Read the original height from the rule. Result `14`. Student lines 1, 3.
- **transform** · Add the translation vector to the original coordinates. Result `(3, 11)`. Student lines 3.

**Research marking criteria**

- M · Read the original height from the rule.
- A · Give the complete correct result.

## PIII-012

**Construction** · two-lines/line-system.

```text
Let f(x) = 2*x+0.
Domain of x: all real numbers.
Let g(x) = -1*x+6.
Find the intersection of the two lines. Give (x, y).
```

**Learning goal** · Solve a pair of linear equations and interpret the intersection (U1.A.8).

**Combined skills** · algebra-expand.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `3c9779f55007eaf95382e0d4e76663e2b8142ef718d018b4d40cad74573a0de2`.

**Independent answer** · `2; 4`.

**Provisional demand** · level 3, 2 steps, 1–5 minutes.

- **eliminate** · Equate the two expressions and solve for the common input. Result `2`. Student lines 1, 2, 3.
- **substitute** · Substitute the common input to find its height. Result `4`. Student lines 1.

**Research marking criteria**

- M · Equate the two expressions and solve for the common input.
- A · Give the complete correct result.

## PIII-016

**Construction** · different-polynomial-factors/product-derivative.

```text
Let f(x) = (x+1)^2+3.
Domain of x: all real numbers.
Let g(x) = 2*x+2.
Find the derivative of f(x)g(x).
```

**Learning goal** · Differentiate a product using both contributions (U34.C.3).

**Combined skills** · power-rule.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `a3ffb67bbc5ad7fbe5eea009b92fe0510e6ac36e60a8fc53215b4e009a2e3751`.

**Independent answer** · `6*x**2 + 12*x + 12`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **expand** · Expand the product before differentiating term by term. Result `2*x**3 + 6*x**2 + 12*x + 8`. Student lines 1, 3.
- **differentiate** · Differentiate the expanded polynomial. Result `6*x**2 + 12*x + 12`. Student lines 4.

**Research marking criteria**

- M · Show a valid differentiation method.
- A · Give the correct derivative.

## PIII-020

**Construction** · cubic-sampling/central-difference.

```text
Let f(x) = x^3+7*x+2.
Domain of x: [-1, 7].
Estimate f'(3) using the central difference with spacing 3.
```

**Learning goal** · Estimate a tangent gradient with symmetric samples (U2.C.2).

**Combined skills** · secant-rate.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `8d5c783fdb96df4b83aa656c95b82af09e15448d4b2d528cb2dced0cd1594d32`.

**Independent answer** · `43`.

**Provisional demand** · level 3, 2 steps, 1–5 minutes.

- **symmetric-samples** · Evaluate both sampled heights. Result `(2, 260)`. Student lines 1, 2, 3.
- **secant** · Divide the height difference by twice the spacing. Result `43`. Student lines 3.

**Research marking criteria**

- M · Evaluate both sampled heights.
- A · Give the complete correct result.

## PIII-024

**Construction** · shifted-square/evaluate.

```text
Let f(x) = (x+0)^2+6.
Domain of x: all real numbers.
Evaluate f at x = 1.
```

**Learning goal** · Evaluate a rule at a permitted input (U1.F.1).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `471578afd6bdda3cdf7e9cef16c311201ebc8e913688b2751731f32fc4a144b1`.

**Independent answer** · `7`.

**Provisional demand** · level 1, 1 steps, 1–3 minutes.

- **substitute** · Substitute the visible input into f. Result `7`. Student lines 1, 3.

**Research marking criteria**

- A · Give the complete correct result.

## PIII-028

**Construction** · factor-product/roots.

```text
Let f(x) = (x+3)*(x+0).
Domain of x: all real numbers.
Find all x with f(x) = 0.
```

**Learning goal** · Recover the zeros of a higher-degree polynomial (U34.A.1).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `4be9e67dbd2b38c4f872522cad7cd535524aa6eaa5abae2063405739c0dda324`.

**Independent answer** · `{-3, 0}`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **rearrange** · Set the difference between the rule and target value to zero. Result `x**2 + 3*x`. Student lines 1, 3.
- **restrict** · Solve for every zero in the displayed domain. Result `{-3, 0}`. Student lines 2, 3.

**Research marking criteria**

- M · Set the difference between the rule and target value to zero.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `{0, 3}` · Read each factor constant as its root without reversing sign. Solve the linear factor equation to get x=-a.

## PIII-032

**Construction** · shifted-square/intersection.

```text
Let f(x) = (x-1)^2+4.
Domain of x: [0, 5].
Find all x with f(x) = 13.
```

**Learning goal** · Find a complete solution set on a restricted domain (U34.A.4).

**Combined skills** · quadratic-vertex.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `8ac5d853d7b2a745453c7cef4f33241729437fb88839924bbe11818cf7cc322e`.

**Independent answer** · `{4}`.

**Provisional demand** · level 3, 2 steps, 1–5 minutes.

- **rearrange** · Set the difference between the rule and target value to zero. Result `x**2 - 2*x - 8`. Student lines 1, 3.
- **restrict** · Solve for every zero in the displayed domain. Result `{4}`. Student lines 2, 3.

**Research marking criteria**

- M · Set the difference between the rule and target value to zero.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `{-2, 4}` · Solve on the real line and skip the interval filter. Intersect the algebraic solution set with the displayed domain.

## PIII-036

**Construction** · factor-product/positive.

```text
Let f(x) = (x+2)*(x+0).
Domain of x: all real numbers.
Find all x for which f(x) > 0.
```

**Learning goal** · Recover the zeros of a higher-degree polynomial (U34.A.1).

**Combined skills** · graph-read.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `e2498c0d701a868e9c5492501ee76663b1b6c0baa77137c37c38e8ff61a33728`.

**Independent answer** · `Union(Interval.open(-oo, -2), Interval.open(0, oo))`.

**Provisional demand** · level 2, 1 steps, 1–4 minutes.

- **sign-intervals** · Use the zeros to solve the strict sign condition. Result `Union(Interval.open(-oo, -2), Interval.open(0, oo))`. Student lines 1, 2, 3.

**Research marking criteria**

- A · Give the complete correct result.

## PIII-040

**Construction** · affine-into-square/compose.

```text
Let f(x) = (x-2)^2+2.
Domain of x: all real numbers.
Let g(x) = 2*x+2.
Evaluate f(g(x)) at x = 2.
```

**Learning goal** · Compose functions in order with valid input domains (U34.A.3).

**Combined skills** · function-value.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `edfbd9c55dd7d3daf3d02db333fff62232873073d61887fad41c16a47f3d08b0`.

**Independent answer** · `18`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **inner** · Evaluate g at the stated input. Result `6`. Student lines 3, 4.
- **outer** · Use the result as the input to f. Result `18`. Student lines 1.

**Research marking criteria**

- M · Evaluate g at the stated input.
- A · Give the complete correct result.

## PIII-044

**Construction** · restricted-square/inverse.

```text
Let f(x) = (x+1)^2+6.
Domain of x: [-1, 4].
Find the single input with f(x) = 15.
```

**Learning goal** · Determine an inverse with its appropriate domain (U34.A.2).

**Combined skills** · function-domain.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `a69771e2c295c2c6322cbb5faf214692bb5c4754930b1f343bc81b5ca4808f56`.

**Independent answer** · `2`.

**Provisional demand** · level 3, 2 steps, 1–5 minutes.

- **rearrange** · Set the difference between the rule and target value to zero. Result `x**2 + 2*x - 8`. Student lines 1, 3.
- **restrict** · Solve for every zero in the displayed domain. Result `{2}`. Student lines 2, 3.

**Research marking criteria**

- M · Set the difference between the rule and target value to zero.
- A · Give the complete correct result.

## PIII-048

**Construction** · shifted-square/range.

```text
Let f(x) = (x-3)^2+5.
Domain of x: [1, 6].
Find the range of f on its stated domain.
```

**Learning goal** · Determine attained outputs on a specified domain (U1.F.1).

**Combined skills** · quadratic-vertex.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `9fd085b6779587d3afc8a854aaa1a91973775bd7ffb033b58a33b557df53cf55`.

**Independent answer** · `Interval(5, 14)`.

**Provisional demand** · level 4, 3 steps, 2–6 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x - 6`. Student lines 1.
- **stationary** · Locate every interior zero of the gradient. Result `{3}`. Student lines 1, 2.
- **endpoints** · Compare the outputs at both endpoints and all interior stationary inputs. Result `[9, 5, 14]`. Student lines 1, 2.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- M · Locate every interior zero of the gradient.
- A · Give the complete correct result.

## PIII-052

**Construction** · shifted-square/axis.

```text
Let f(x) = (x+0)^2+4.
Domain of x: all real numbers.
Find the axis of symmetry of the graph of f.
```

**Learning goal** · Locate and interpret the vertex of a quadratic (U1.F.4).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `a6dbbf87ea66d96defd388df3dd0dba87de6508fd9d7da33f840059a8928e201`.

**Independent answer** · `0`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x`. Student lines 1.
- **symmetry** · The quadratic is symmetric about its stationary input. Result `0`. Student lines 1.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- A · Give the complete correct result.

## PIII-056

**Construction** · shifted-cube/derivative.

```text
Let f(x) = (2*x+3)^3+3.
Domain of x: all real numbers.
Find f'(x).
```

**Learning goal** · Differentiate a composition including the inner factor (U34.C.3).

**Combined skills** · power-rule.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `2ab6d869f68c63434672c5e9894b80d23ff5104303c559de4177c352fcb6bb7d`.

**Independent answer** · `6*(2*x + 3)**2`.

**Provisional demand** · level 1, 1 steps, 1–3 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `6*(2*x + 3)**2`. Student lines 1.

**Research marking criteria**

- A · Give the complete correct result.

**Diagnosable response pattern**

- `3*(2*x + 3)**2` · Differentiate the cube while omitting the inner factor. Multiply by the derivative of the inner rule.

## PIII-060

**Construction** · shifted-square/rate.

```text
Let f(x) = (x-1)^2+2.
Domain of x: all real numbers.
Calculate f'(2).
```

**Learning goal** · Interpret tangent gradient as instantaneous change (U1.C.3).

**Combined skills** · power-rule.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `1a408a29520c9da99e875c185948f84390023136e9318f91a7c9bf57a5045040`.

**Independent answer** · `2`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x - 2`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `2`. Student lines 3.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `3` · Evaluate the original rule at the stated input. Differentiate the function before evaluating at the point.

## PIII-064

**Construction** · shifted-square/tangent.

```text
Let f(x) = (x+2)^2+6.
Domain of x: all real numbers.
Find the equation y = mx + c of the tangent at x = 0. Give (m, c).
```

**Learning goal** · Construct a tangent using its point and slope (U34.C.4).

**Combined skills** · tangent-rate.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `0a98f3d4a9a1c2579bab92149b3be336f6ed1ed660efd46bff3cc9a94087a46f`.

**Independent answer** · `4; 10`.

**Provisional demand** · level 3, 3 steps, 2–5 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x + 4`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `4`. Student lines 3.
- **tangent-intercept** · Use the visible point and its gradient in y = mx + c. Result `10`. Student lines 1, 3.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- M · Evaluate the derivative at the stated input.
- A · Give the complete correct result.

## PIII-068

**Construction** · two-stationary-cubic/stationary.

```text
Let f(x) = x^3-27*x+5.
Domain of x: [-4, 4].
Find all stationary inputs strictly inside the stated domain.
```

**Learning goal** · Locate stationary points and classify via sign change (U2.C.5).

**Combined skills** · solve-quadratic.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `6a70c4e9dee1854d04fd3acbdb7aee41382dce73186ba2def9d175a40169cf2b`.

**Independent answer** · `{-3, 3}`.

**Provisional demand** · level 3, 2 steps, 1–5 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `3*x**2 - 27`. Student lines 1.
- **stationary** · Locate every interior zero of the gradient. Result `{-3, 3}`. Student lines 1, 2.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- A · Give the complete correct result.

## PIII-072

**Construction** · concave-square/maximum.

```text
Let f(x) = -(x+1)^2+4.
Domain of x: [-2, 1].
Find the maximum value of f on the stated domain.
```

**Learning goal** · Compare stationary values with endpoints on a closed interval (U34.C.5).

**Combined skills** · quadratic-vertex.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `12fc592875ceb4c5f2b992b2c801f528cb48878d4357791a1fe95913d521a581`.

**Independent answer** · `4`.

**Provisional demand** · level 4, 3 steps, 2–6 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `-2*x - 2`. Student lines 1.
- **stationary** · Locate every interior zero of the gradient. Result `{-1}`. Student lines 1, 2.
- **endpoints** · Compare the outputs at both endpoints and all interior stationary inputs. Result `[3, 4, 0]`. Student lines 1, 2.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- M · Locate every interior zero of the gradient.
- A · Give the complete correct result.

## PIII-076

**Construction** · affine-sign-crossing/integral.

```text
Let f(x) = 2*(x-3).
Domain of x: [1, 8].
Find the signed integral of f over the stated domain.
```

**Learning goal** · Evaluate signed accumulation using an antiderivative (U34.C.8).

**Combined skills** · anti-power.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `331328104c4fec42634ba9a93879cd33b9342b5804bb93ba37f7eb4d31e1a12a`.

**Independent answer** · `21`.

**Provisional demand** · level 2, 2 steps, 1–4 minutes.

- **antiderivative** · Integrate each polynomial term. Result `x**2 - 6*x`. Student lines 1.
- **accumulate** · Evaluate the required accumulation. Result `21`. Student lines 2, 3.

**Research marking criteria**

- M · Integrate each polynomial term.
- A · Give the complete correct result.

## PIII-080

**Construction** · affine-sign-crossing/area.

```text
Let f(x) = 3*(x+0).
Domain of x: [-2, 6].
Find the geometric area between f and the x-axis over the stated domain.
```

**Learning goal** · Find geometric area including required breakpoints (U34.C.10).

**Combined skills** · definite-integral.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `12ee0afe09a85b5fe7afb9143306379ee03927f06ef5bdb0ce99f74ffede5dc8`.

**Independent answer** · `60`.

**Provisional demand** · level 6, 3 steps, 2–8 minutes.

- **antiderivative** · Integrate each polynomial term. Result `3*x**2/2`. Student lines 1.
- **partition** · Split the interval at all interior zeros. Result `[-2, 0, 6]`. Student lines 1, 2.
- **accumulate** · Evaluate the required accumulation. Result `60`. Student lines 2, 3.

**Research marking criteria**

- M · Find a valid antiderivative.
- M · Split at all interior zeros.
- A · Add the magnitudes to obtain the geometric area.

**Diagnosable response pattern**

- `48` · Integrate once over the whole interval. Split at crossings and add magnitudes of the separate contributions.

## PIII-084

**Construction** · affine-sign-crossing/average.

```text
Let f(x) = 1*(x+3).
Domain of x: [-5, 1].
Find the average value of f over the stated domain.
```

**Learning goal** · Evaluate signed accumulation using an antiderivative (U34.C.8).

**Combined skills** · secant-rate.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `719366f0e91b5cb39adfc312d44bda5c22367883bbba37018cbc7bff71377994`.

**Independent answer** · `1`.

**Provisional demand** · level 3, 3 steps, 2–5 minutes.

- **antiderivative** · Integrate each polynomial term. Result `x**2/2 + 3*x`. Student lines 1.
- **normalise** · Divide the signed integral by the interval length. Result `1`. Student lines 2, 3.
- **accumulate** · Evaluate the required accumulation. Result `1`. Student lines 2, 3.

**Research marking criteria**

- M · Integrate each polynomial term.
- M · Divide the signed integral by the interval length.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `6` · Keep the integral without dividing by length. Divide the signed integral by the interval length.

## PIII-088

**Construction** · affine/initial.

```text
Let f(x) = 4*x+1.
Domain of x: all real numbers.
Find F(x) given F'(x) = f(x) and F(0) = 5.
```

**Learning goal** · Find a specific antiderivative from an initial value (U2.C.6).

**Combined skills** · anti-power.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `e8e5a66391bb7e5e5abac0186a03d316d032997fc0a4fa46db6b23b5c2354a57`.

**Independent answer** · `2*x**2 + x + 5`.

**Provisional demand** · level 4, 3 steps, 2–5 minutes.

- **antiderivative** · Integrate each polynomial term. Result `2*x**2 + x`. Student lines 1.
- **initial-condition** · Find the additive constant using F(0). Result `5`. Student lines 3.
- **recover** · Add the calculated constant. Result `2*x**2 + x + 5`. Student lines 3.

**Research marking criteria**

- M · Integrate each polynomial term.
- M · Find the additive constant using F(0).
- A · Give the complete correct result.

**Diagnosable response pattern**

- `2*x**2 + x` · Integrate the derivative and leave the constant at zero. Use the observed initial condition to determine the constant.

## PIII-092

**Construction** · volume-polynomial/unit-rate.

```text
Let f(x) = 3*x^2+4.
Domain of x: [0, 8].
Input unit: h. Output unit: L.
Find the instantaneous rate at x = 4. Give your answer in L/h.
```

**Learning goal** · Interpret tangent gradient as instantaneous change (U1.C.3).

**Combined skills** · power-rule.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `54c8f9cd370f5e3d84941ca0deded40eab26f1eeddcbb555ca008eb43b1bf1d6`.

**Independent answer** · `24`.

**Provisional demand** · level 4, 3 steps, 2–5 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `6*x`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `24`. Student lines 4.
- **units** · Express the derivative in output units per input unit. Result `L/h`. Student lines 3, 4.

**Research marking criteria**

- M · Differentiate the displayed polynomial.
- M · Evaluate the derivative at the stated input.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `52` · Evaluate the original rule at the stated input. Differentiate the function before evaluating at the point.

## PIII-096

**Construction** · shifted-square/tangent-parts.

```text
Let f(x) = (x-2)^2+3.
Domain of x: all real numbers.
(a) Find the gradient of f at x = 3.
(b) Using the gradient from part (a), find the y-intercept of that tangent.
```

**Learning goal** · Construct a tangent using its point and slope (U34.C.4).

**Combined skills** · tangent-rate.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `e34f8d0d95efb2b8da3f2ec3c5b4330f17a5b66dc4479fc60de614807d88ac9f`.

**Independent answer** · `2; -2`.

**Provisional demand** · level 4, 3 steps, 2–6 minutes.

- **differentiate** · Differentiate the displayed polynomial. Result `2*x - 4`. Student lines 1.
- **gradient** · Evaluate the derivative at the stated input. Result `2`. Student lines 3, 4.
- **tangent-intercept** · Use the visible point and its gradient in y = mx + c. Result `-2`. Student lines 1, 3, 4.

**Research marking criteria**

- M · Show a valid differentiation method.
- A · Give the correct gradient.
- A · Compute the intercept from the point and gradient. Follow-through applies.

**Diagnosable response pattern**

- `2; 4` · Use the tangent point's ordinate as the intercept. Derive the intercept from c=f(a)-m*a.

## PIII-100

**Construction** · repeated-trials/binomial-point.

```text
X counts successes in 5 independent trials. Each has success probability 3/5.
Find P(X = 2).
```

**Learning goal** · Translate discrete count wording and evaluate its probability (U34.P.7).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `6c738900090106014710cdc1ff6359d9c39eef24b6dda401e2b02e5950210b6d`.

**Independent answer** · `144/625`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(32, 3125), Fraction(48, 625), Fraction(144, 625), Fraction(216, 625), Fraction(162, 625), Fraction(243, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `144/625`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## PIII-104

**Construction** · repeated-trials/binomial-tail.

```text
X counts successes in 5 independent trials. Each has success probability 4/5.
Find P(X >= 5).
```

**Learning goal** · Translate discrete count wording and evaluate its probability (U34.P.7).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `3c8d2d53b67069a0901314e603fa1c7335046c676583af2cdc942d9bffcdd534`.

**Independent answer** · `1024/3125`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(1, 3125), Fraction(4, 625), Fraction(32, 625), Fraction(128, 625), Fraction(256, 625), Fraction(1024, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `1024/3125`. Student lines 1, 2.

**Research marking criteria**

- M · Identify the binomial parameters from the model.
- M · Include every count that meets the event.
- A · Give the correct exact probability.

**Diagnosable response pattern**

- `0` · Start one count above the inclusive boundary. Use the displayed count as the first included term.

## PIII-108

**Construction** · repeated-trials/binomial-window.

```text
X counts successes in 5 independent trials. Each has success probability 2/5.
Find P(1 <= X <= 3).
```

**Learning goal** · Translate discrete count wording and evaluate its probability (U34.P.7).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `90f159afa1f80f62bfabf332a1b45472b86c85dc0199a6864366a41971fd3887`.

**Independent answer** · `522/625`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(243, 3125), Fraction(162, 625), Fraction(216, 625), Fraction(144, 625), Fraction(48, 625), Fraction(32, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `522/625`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## PIII-112

**Construction** · repeated-trials/binomial-mean.

```text
X counts successes in 5 independent trials. Each has success probability 3/5.
Find the expected value of X.
```

**Learning goal** · Calculate a probability-weighted expectation (U34.P.4).

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `f23a76e9b9806255be535bb876938c7878ee0fd597e5bf6f73a3b85a9389ca27`.

**Independent answer** · `3`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(32, 3125), Fraction(48, 625), Fraction(144, 625), Fraction(216, 625), Fraction(162, 625), Fraction(243, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `3`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

## PIII-116

**Construction** · repeated-trials/binomial-variance.

```text
X counts successes in 5 independent trials. Each has success probability 4/5.
Find the variance of X.
```

**Learning goal** · Calculate a probability-weighted expectation (U34.P.4).

**Combined skills** · random-variable.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `b8083ffcf2bf07c4a390721b400821f697d9c52f57ee321ef0d74f31377ce247`.

**Independent answer** · `4/5`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(1, 3125), Fraction(4, 625), Fraction(32, 625), Fraction(128, 625), Fraction(256, 625), Fraction(1024, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `4/5`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `84/5` · Compute the uncentred second moment. Use the centred second moment or subtract the squared mean.

## PIII-120

**Construction** · repeated-trials/binomial-conditional.

```text
X counts successes in 5 independent trials. Each has success probability 2/5.
Find P(X >= 3 given X >= 1).
```

**Learning goal** · Compute conditional probability in the reduced sample space (U2.P.3).

**Combined skills** · binomial-event.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `2efd1e1ddf19ee0deea3916b5c43d1ff92e5efadbb1e1bacec581a7369772d8a`.

**Independent answer** · `496/1441`.

**Provisional demand** · level 5, 2 steps, 1–5 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(243, 3125), Fraction(162, 625), Fraction(216, 625), Fraction(144, 625), Fraction(48, 625), Fraction(32, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `496/1441`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `992/3125` · Calculate the joint event and omit the division. Renormalise by the probability of the condition.

## PIII-124

**Construction** · repeated-trials/binomial-not-all.

```text
X counts successes in 5 independent trials. Each has success probability 3/5.
Find the probability that the trials are not all successful.
```

**Learning goal** · Compute the probability of a union from overlap evidence (U2.P.2).

**Combined skills** · binomial-event.

**Controlled student-copy verification** · MATH_VERIFIED. Exact agreement in the controlled student-facing protocol.

**Student copy SHA-256** · `ba619dff37a5c34e13a0a2b573215489343bd20d0ab0e8a71af41bfb4cd9f7ef`.

**Independent answer** · `2882/3125`.

**Provisional demand** · level 3, 2 steps, 1–4 minutes.

- **distribution** · Accumulate the exact weights of ordered outcomes by success count. Result `[Fraction(32, 3125), Fraction(48, 625), Fraction(144, 625), Fraction(216, 625), Fraction(162, 625), Fraction(243, 3125)]`. Student lines 1.
- **event** · Select the requested event weights or compute the requested moment. Result `2882/3125`. Student lines 1, 2.

**Research marking criteria**

- M · Accumulate the exact weights of ordered outcomes by success count.
- A · Give the complete correct result.

**Diagnosable response pattern**

- `243/3125` · Compute the all-success event. Subtract the all-success probability from one.

## Frozen failure examples

### number · REJECTED

```text
Let f(x) = x^2+5*x+3.
Domain of x: all real numbers.
Factor f(x) into linear factors over the reals.
```

The observed student conditions disagree with the construction.

### omission · ABSTAINED

```text
Let f(x) = (x-3)^2+5.
Find the range of f on its stated domain.
```

Missing or unsupported domain statement.

### domain · REJECTED

```text
Let f(x) = (x+1)^2+6.
Domain of x: [-4, 4].
Find the single input with f(x) = 15.
```

The observed student conditions disagree with the construction.

### probability boundary · REJECTED

```text
X counts successes in 5 independent trials. Each has success probability 4/5.
Find P(X >= 4).
```

The observed student conditions disagree with the construction.

### unit · REJECTED

```text
Let f(x) = 3*x^2+4.
Domain of x: [0, 8].
Input unit: min. Output unit: L.
Find the instantaneous rate at x = 4. Give your answer in L/h.
```

The observed student conditions disagree with the construction.

### multipart · ABSTAINED

```text
Let f(x) = (x-2)^2+3.
Domain of x: all real numbers.
(a) Find the gradient of f at x = 3.
(b) Using the gradient from part (c), find the y-intercept of that tangent.
```

Unsupported task or part dependency.
