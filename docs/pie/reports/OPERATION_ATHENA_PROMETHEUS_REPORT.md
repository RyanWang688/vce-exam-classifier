# Operation Athena P-IV · Project Prometheus

## 基线、实测及验收状态

| 指标 | P-III 对照 | P-IV 实测 | 状态 |
|---|---:|---:|---|
| 旧版回归 | 30 道条件复算；128 道受控题面；30 个 A1 | 全部通过，严格套件 27/27、跳过 0 | VERIFIED |
| C1 冻结组合请求 | 25 项已有单目标；固定家族无通用组合入口 | 95/100 全请求数学有效交付；新组合 70/75 | VERIFIED（本地受控） |
| 有依赖的高级开发题 | 单家族或少量两段链 | 60 个不同题面及至少 3 层依赖，覆盖 6 种顶层结构 | VERIFIED（结构证据） |
| 同目标六档设计 | 六组未覆盖完整六阶 | 六组各六个递进阶段，共 36 例 | PROVISIONAL |
| 动态错误机制 | 13 | 43 类实测出现，其中每类都有非等价错误答案和可生成补救题 | VERIFIED（研究对象） |
| 模拟评分 | 64 | 200 个预登记类型情景，含 160 份类型化和 40 份自由文本弃权 | VERIFIED（机制） |
| 成套排版 | Markdown 研究卷 | 第一套 40 分，已做版面检查的 9 页学生卷和 8 页教师卷 | PARTIAL（外评待完成） |

保留 67 个微技能、133 条知识关系、284 个官方来源定位、P-III 学生卷、教师卷和原 32 题盲审包。P-IV 以 `da7a0b8` 为基线。冻结依赖 `44367ad` 由 Git 对象提取。Claude TITAN 在文档研发工作区继续开发，最后核对远端 main 为 `900ba523`。Gemini 已发布数学分支仍为 `44367ad`。本地看到未发布 NEXUS 契约与实现，公开冻结整题接口 BLOCKED。保留 `athena-student-document-v1` 本地契约测试。封存数据未使用，外部付费 API 调用数 0。

## 组合、认知及数学验证

数学对象、请求和依赖图分层。给定函数复合、定义域、参数分析和两条路线的请求，求解图反向补足导数、驻点、端点比较及值域，然后用单调分支和截线方程两种证据核对解数。面积反求路线连接零点、符号区间、各段积分、完整积分和纵向平移。离散概率从质量表到条件概率及矩，连续概率从归一化密度到积分。扩展对象覆盖有界正弦余弦族中的中心整周期余弦、两段连续仿射帐篷、正系数指数和受限自然对数。图像阅读及通用现实建模保持 BLOCKED。组合实例由各能力交叉生成，当前保证域是列出的有限对象与操作域。

C1 在动工前冻结 100 个 ID、种子、目标及最小依赖深度。中间结果 75/100，加入对数与连续密度后 85/100，再加入三角与分段边界证据后 95/100。最终 25/25 已有单目标、70/75 新组合通过，18 个实际依赖图签名。95 个可行请求全部构造、独立读取可见题面并获精确数学证据。5 个图示证据请求在构造前报告超出范围，保留全分母。95% 是本地工程交付率；教师认可与生产交付均为 0/100。独立设计评审和真实考试效用仍未测。 [冻结 C1 清单](../../../pie/tests/fixtures/prometheus-C1.json) · [实测 JSON](PIV-metrics.json)

六组题按照 1、3、5、7、9、10 的**设计档**展示。每档引入新的数学决策，例如由一次求根扩展到参数高度分类、由单段积分扩展到符号分区与逆向面积控制。高级开发批次 60/60 具有至少 3 层可追溯依赖和至少三个决策类别。首轮发现同组一次参数碰撞，去重后重选不同题面。36 个展示由下文逐题列出。真实 VCE 等级保持 PROVISIONAL。

语义三路分别报告指纹、数学条件以及求解。读题模块不使用 P-III TASKS 或新构造器 prompt 表。固定变体矩阵含 18 个等价改写或记号、12 个损坏域或子题引用，另外包含独立措辞概率题、有条件变化而方差答案保持相同、零解/两解、分段连接给出两个不同值的测试。合法改写可出现“指纹变化、语义等价、数学通过”。有效的数值变更及答案不变的条件变更，均与原构造分开。三角或分段题的独立局部求解证据已验证；超出受控语法的自然语言、图表与正式跨引擎端到端仍 BLOCKED。

## 教学映射、诊断与评分

25 种数学操作映射带官方定位的技能或推理证据。微技能索引覆盖为 284/284 的定位记录；教学语义覆盖、独立课程分类准确率及真实教师批准各有独立分母。审计对 32 个旧家族应用规则并保留旧标签，识别 4 个家族、16 道开发题的可疑标签。PIII-028 是二次求根，PIII-116 是方差，PIII-124 是补事件。还识别出正区间题需要不等式和范围证据。实际操作、教学映射及所有理由见指标。课程分类教师金标 BLOCKED。 [VCAA Mathematical Methods Study Design](https://www.vcaa.vic.edu.au/curriculum/vce-curriculum/vce-study-designs/mathematical-methods/vce-mathematical-methods)

43 个活跃错误机制包含适用条件、错误推导、计算结果及精确非等价检查。候选答案可对应多种解释。语义相同的重复尝试保留一条证据。示例包括把外函数定义域直接当作输入域、负仿射映射漏掉次序反转、把未归一化相交概率作为条件概率、把极小阈值误记成一个可行值。对每个活跃错误机制生成了可复核的补救题。混合错误按题和步骤保留候选；模拟匹配不代表学生掌握或真实教学成效。

评分检查沿求解图传播。200 个分层模拟含 40 完整、40 等价、40 不完整、40 正确结果伴随无效或未支持的方法、40 自由文本。另有方法证据回归验证等价原函数、非法原函数及平衡常数的错误传递。自由书写评分为 0/40 可验证，其余 40 均弃权。准确性分受依据和方法约束，正确数字不会修复无效证明。真实教师一致性 BLOCKED。

## 考试与外部验收

首套 8 题、40 分，阅读 15 分钟、作答 60 分钟、无技术使用。题目覆盖四领域，包含复合函数与完整参数分类、面积与平衡平移、连续概率和分段规则。7/7 工程蓝图约束通过。学生和教师 PDF 用相同冻结图，学生版含作答区，教师版含方法、答案、依赖证据及评分。逐页渲染修复了两处孤立续页，并检查公式、区间、参数表和分页。 [VCAA 考试规范 v3](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)

课程适切性、时间及难度梯度、学生区分度、开放数学理解和跨题库原创性仍待评审。题面与结构重复控制按本卷检验，历史语料比对 NOT RUN。先评审这套卷，再制作其余四套。外部教师 0/2，生产 **HOLD**。 [双教师协议](PIV-teacher-review-protocol.md) · [43 项盲审包](PIV-teacher-blind-pack.md)

## 复现与 Git

已验证的 PDF SHA-256：

- 学生版 `8c2f66a09aeba834b7bf1bb5c52fb8a0586a0a051d3b84a3bd80bb7a8e77bc3b`，9 页。
- 教师版 `3f68dcadd39061413a5ff557897ea0936fb4577c3322a51bb4540f9c111bc0c5`，8 页。

PDF 在工作树 `output/pdf/`，版本化出版工具可按 [复现说明](../../../pie/README.md) 重建。初始冻结 `5494730`，对象图与数学语义检查点 `c684281`，最终版本由引入本报告的提交解析。公开仓库中的产物是自主开发的题目和证据。依赖、测试用例与发布记录分支为 `feature/pedagogical-intelligence-engine`，未合并上游。下一阶段先验证冻结 NEXUS 正式服务，并取得两份外部教师独立结果。

# 36 道原创开发题及完整验证轨迹

## Domain-preserving composition

### 设计档 1 · `9643f990640d`

**教学技能及来源定位** · composition (U34.A.3)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).

### 设计档 3 · `e6e45ec5d4dd`

**教学技能及来源定位** · composition (U34.A.3), function-domain (U1.F.1)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
(b) Determine the admissible inputs of h.
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-3, 6)`。证据 · Check both image endpoints and the order of the affine map.

### 设计档 5 · `1ae6ddd25601`

**教学技能及来源定位** · composition (U34.A.3), function-domain (U1.F.1), solve-quadratic (U1.A.7)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
(b) Determine the admissible inputs of h.
(c) Find all zeros of h on its admissible domain. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-3, 6)`。证据 · Check both image endpoints and the order of the affine map.
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-2, 4}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.

### 设计档 7 · `2b1fab0fa4fd`

**教学技能及来源定位** · composition (U34.A.3), function-domain (U1.F.1), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
(b) Determine the admissible inputs of h.
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-3, 6)`。证据 · Check both image endpoints and the order of the affine map.
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-2, 4}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-3, -2), Interval.Lopen(4, 6)), Interval.open(-2, 4))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.

### 设计档 9 · `57e606d1d4d1`

**教学技能及来源定位** · composition (U34.A.3), function-domain (U1.F.1), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), power-rule (U2.C.4), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
(b) Determine the admissible inputs of h.
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
(e) Differentiate h with respect to x. Use (a).
(f) Locate the stationary inputs in the interior of the domain. Use (b), (e).
(g) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (f).
(h) Give the exact range of h. Use (g).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-3, 6)`。证据 · Check both image endpoints and the order of the affine map.
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-2, 4}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-3, -2), Interval.Lopen(4, 6)), Interval.open(-2, 4))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) derivative** · 依赖 a。Differentiate the polynomial term by term. 结果 `4*x - 4`。证据 · Verify each coefficient using the power rule.
- **(f) stationary** · 依赖 b, e。Find the zeros of the derivative strictly between the boundaries. 结果 `{1}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(g) extrema** · 依赖 f。Compare the candidate (input, value) pairs ((-3, 14), (1, -18), (6, 32)). 结果 `(-18, 32)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(h) range** · 依赖 g。Use the attained extreme values and continuity between them. 结果 `Interval(-18, 32)`。证据 · The intermediate value theorem fills the closed interval between these values.

### 设计档 10 · `0212bd391d2b`

**教学技能及来源定位** · composition (U34.A.3), function-domain (U1.F.1), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), power-rule (U2.C.4), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1), parameter-case (U34.A.5)。

```text
Let f(x) = 2*(x + 2)^2 - 18 for x in [-6, 3].
Let g(x) = x - 3 for x in [-5, 8].
Define h = f composed with g.
(a) Expand the formula for h(x).
(b) Determine the admissible inputs of h.
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
(e) Differentiate h with respect to x. Use (a).
(f) Locate the stationary inputs in the interior of the domain. Use (b), (e).
(g) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (f).
(h) Give the exact range of h. Use (g).
(i) Classify the real values of k by the number of solutions to h(x) = k on the admissible domain. Use (h).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `2*x**2 - 4*x - 16`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-3, 6)`。证据 · Check both image endpoints and the order of the affine map.
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-2, 4}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-3, -2), Interval.Lopen(4, 6)), Interval.open(-2, 4))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) derivative** · 依赖 a。Differentiate the polynomial term by term. 结果 `4*x - 4`。证据 · Verify each coefficient using the power rule.
- **(f) stationary** · 依赖 b, e。Find the zeros of the derivative strictly between the boundaries. 结果 `{1}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(g) extrema** · 依赖 f。Compare the candidate (input, value) pairs ((-3, 14), (1, -18), (6, 32)). 结果 `(-18, 32)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(h) range** · 依赖 g。Use the attained extreme values and continuity between them. 结果 `Interval(-18, 32)`。证据 · The intermediate value theorem fills the closed interval between these values.
- **(i) parameter** · 依赖 h。Split at the vertex. The endpoint and turning heights are ((-3, 14), (1, -18), (6, 32)). Count one preimage per monotone branch, counting a shared turning point only once. 结果 `((Interval.open(-oo, -18), 0), ({-18}, 1), (Interval.open(-18, 14), 2), ({14}, 2), (Interval.open(14, 32), 1), ({32}, 1), (Interval.open(32, oo), 0))`。证据 · Cross-check every open height band and exact boundary using the domain-filtered equation f(x)=k. Counts are constant within open bands because no endpoint or turning height is crossed.

## Find and interpret extreme values

### 设计档 1 · `6720ec02bfb9`

**教学技能及来源定位** · power-rule (U2.C.4)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
(a) Differentiate f with respect to x.
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.

### 设计档 3 · `8f2616d8a9bd`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), stationary-points (U2.C.5)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Locate the stationary inputs in the interior of the domain. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-7, -2)`。证据 · Read the stated closed interval.
- **(c) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{-5}`。证据 · Check every root of the affine derivative and exclude endpoints.

### 设计档 5 · `63de1a79ebd7`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), stationary-points (U2.C.5), closed-extremum (U34.C.5)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(d) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (c).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-7, -2)`。证据 · Read the stated closed interval.
- **(c) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{-5}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(d) extrema** · 依赖 c。Compare the candidate (input, value) pairs ((-7, 9), (-5, -3), (-2, 24)). 结果 `(-3, 24)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.

### 设计档 7 · `b75f5eeeed67`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(d) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (c).
(e) Give the exact range of f. Use (d).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-7, -2)`。证据 · Read the stated closed interval.
- **(c) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{-5}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(d) extrema** · 依赖 c。Compare the candidate (input, value) pairs ((-7, 9), (-5, -3), (-2, 24)). 结果 `(-3, 24)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(e) range** · 依赖 d。Use the attained extreme values and continuity between them. 结果 `Interval(-3, 24)`。证据 · The intermediate value theorem fills the closed interval between these values.

### 设计档 9 · `59e08e67539a`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1), tangent-line (U34.C.4)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
The tangent input is x = -4.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(d) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (c).
(e) Give the exact range of f. Use (d).
(f) Find the tangent to y = f(x) at the stated input. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-7, -2)`。证据 · Read the stated closed interval.
- **(c) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{-5}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(d) extrema** · 依赖 c。Compare the candidate (input, value) pairs ((-7, 9), (-5, -3), (-2, 24)). 结果 `(-3, 24)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(e) range** · 依赖 d。Use the attained extreme values and continuity between them. 结果 `Interval(-3, 24)`。证据 · The intermediate value theorem fills the closed interval between these values.
- **(f) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = -4. 结果 `6*x + 24`。证据 · The function minus the tangent has a double zero at the contact input.

### 设计档 10 · `fe7fb9308531`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1), tangent-line (U34.C.4), parameter-case (U34.A.5)。

```text
Let f(x) = 3*(x + 5)^2 - 3 for x in [-7, -2].
The tangent input is x = -4.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(d) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (c).
(e) Give the exact range of f. Use (d).
(f) Find the tangent to y = f(x) at the stated input. Use (a), (b).
(g) Classify the real values of k by the number of solutions to f(x) = k on the admissible domain. Use (e).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x + 30`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-7, -2)`。证据 · Read the stated closed interval.
- **(c) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{-5}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(d) extrema** · 依赖 c。Compare the candidate (input, value) pairs ((-7, 9), (-5, -3), (-2, 24)). 结果 `(-3, 24)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(e) range** · 依赖 d。Use the attained extreme values and continuity between them. 结果 `Interval(-3, 24)`。证据 · The intermediate value theorem fills the closed interval between these values.
- **(f) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = -4. 结果 `6*x + 24`。证据 · The function minus the tangent has a double zero at the contact input.
- **(g) parameter** · 依赖 e。Split at the vertex. The endpoint and turning heights are ((-7, 9), (-5, -3), (-2, 24)). Count one preimage per monotone branch, counting a shared turning point only once. 结果 `((Interval.open(-oo, -3), 0), ({-3}, 1), (Interval.open(-3, 9), 2), ({9}, 2), (Interval.open(9, 24), 1), ({24}, 1), (Interval.open(24, oo), 0))`。证据 · Cross-check every open height band and exact boundary using the domain-filtered equation f(x)=k. Counts are constant within open bands because no endpoint or turning height is crossed.

## Accumulate signed and geometric quantities

### 设计档 1 · `dda2d34a241f`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.

### 设计档 3 · `85ec85c12f72`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8), solve-quadratic (U1.A.7)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
(c) Find all zeros of f on its admissible domain. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.
- **(c) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 6}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.

### 设计档 5 · `6d20c0751c7e`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
(c) Find all zeros of f on its admissible domain. Use (a).
(d) Give the intervals on which f is positive or negative. Use (c).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.
- **(c) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 6}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(6, 9)), Interval.open(0, 6))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.

### 设计档 7 · `ee033dc01a27`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), area-between (U34.C.10)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
(c) Find all zeros of f on its admissible domain. Use (a).
(d) Give the intervals on which f is positive or negative. Use (c).
(e) Find the signed integral on each interval between consecutive zeros and endpoints. Use (d).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.
- **(c) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 6}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(6, 9)), Interval.open(0, 6))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) partition** · 依赖 d。Split at (-1, 0, 6, 9) and subtract antiderivative values on each segment. 结果 `(10/3, -36, 36)`。证据 · Each interval has fixed sign; verify the contribution against the midpoint sign.

### 设计档 9 · `90e709bdc06e`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), area-between (U34.C.10)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
(c) Find all zeros of f on its admissible domain. Use (a).
(d) Give the intervals on which f is positive or negative. Use (c).
(e) Find the signed integral on each interval between consecutive zeros and endpoints. Use (d).
(f) Find the geometric area between f and the horizontal axis over its admissible domain. Use (b), (e).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.
- **(c) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 6}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(6, 9)), Interval.open(0, 6))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) partition** · 依赖 d。Split at (-1, 0, 6, 9) and subtract antiderivative values on each segment. 结果 `(10/3, -36, 36)`。证据 · Each interval has fixed sign; verify the contribution against the midpoint sign.
- **(f) area** · 依赖 b, e。Sum the magnitudes of the verified signed contributions (10/3, -36, 36). 结果 `226/3`。证据 · Check the sign partition and that split integrals sum to the original signed integral.

### 设计档 10 · `b5808feba2f7`

**教学技能及来源定位** · function-domain (U1.F.1), definite-integral (U34.C.8), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), area-between (U34.C.10), definite-integral (U34.C.9)。

```text
Let f(x) = (x - 3)^2 - 9 for x in [-1, 9].
(a) Determine the admissible inputs of f.
(b) Find the signed integral of f over its admissible domain. Use (a).
(c) Find all zeros of f on its admissible domain. Use (a).
(d) Give the intervals on which f is positive or negative. Use (c).
(e) Find the signed integral on each interval between consecutive zeros and endpoints. Use (d).
(f) Find the geometric area between f and the horizontal axis over its admissible domain. Use (b), (e).
(g) Find the constant c such that f(x) + c has signed integral zero over the admissible domain. Use (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 9)`。证据 · Read the stated closed interval.
- **(b) integral** · 依赖 a。Evaluate [x**3/3 - 3*x**2] at 9 and -1 and subtract. 结果 `10/3`。证据 · Differentiate the antiderivative to recover the integrand.
- **(c) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 6}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(6, 9)), Interval.open(0, 6))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) partition** · 依赖 d。Split at (-1, 0, 6, 9) and subtract antiderivative values on each segment. 结果 `(10/3, -36, 36)`。证据 · Each interval has fixed sign; verify the contribution against the midpoint sign.
- **(f) area** · 依赖 b, e。Sum the magnitudes of the verified signed contributions (10/3, -36, 36). 结果 `226/3`。证据 · Check the sign partition and that split integrals sum to the original signed integral.
- **(g) balance** · 依赖 b。Use integral(f+c) = 10/3 + (10)c and solve for zero. 结果 `-1/3`。证据 · Substitute the constant back. A nonzero interval length establishes uniqueness.

## Characterise the preimages of a target

### 设计档 1 · `2851d2fc48af`

**教学技能及来源定位** · function-domain (U1.F.1), solve-quadratic (U1.A.7)。

```text
Let f(x) = (x - 2)^2 - 9 for x in [-2, 8].
(a) Determine the admissible inputs of f.
(b) Find all zeros of f on its admissible domain. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Read the stated closed interval.
- **(b) roots** · 依赖 a。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.

### 设计档 3 · `ee4f016b46ee`

**教学技能及来源定位** · function-domain (U1.F.1), composition (U34.A.3), solve-quadratic (U1.A.7)。

```text
Let f(x) = (x - 7)^2 - 36 for x in [-1, 19].
Let g(x) = 2*x + 3 for x in [-4, 10].
Define h = f composed with g.
(a) Determine the admissible inputs of h.
(b) Expand the formula for h(x).
(c) Find all zeros of h on its admissible domain. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Check both image endpoints and the order of the affine map.
- **(b) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `4*x**2 - 16*x - 20`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.

### 设计档 5 · `e147ed9d6ade`

**教学技能及来源定位** · function-domain (U1.F.1), composition (U34.A.3), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4)。

```text
Let f(x) = (x - 7)^2 - 36 for x in [-1, 19].
Let g(x) = 2*x + 3 for x in [-4, 10].
Define h = f composed with g.
(a) Determine the admissible inputs of h.
(b) Expand the formula for h(x).
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Check both image endpoints and the order of the affine map.
- **(b) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `4*x**2 - 16*x - 20`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-2, -1), Interval.Lopen(5, 8)), Interval.open(-1, 5))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.

### 设计档 7 · `4763b150865b`

**教学技能及来源定位** · function-domain (U1.F.1), composition (U34.A.3), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), power-rule (U2.C.4), stationary-points (U2.C.5)。

```text
Let f(x) = (x - 7)^2 - 36 for x in [-1, 19].
Let g(x) = 2*x + 3 for x in [-4, 10].
Define h = f composed with g.
(a) Determine the admissible inputs of h.
(b) Expand the formula for h(x).
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
(e) Differentiate h with respect to x. Use (b).
(f) Locate the stationary inputs in the interior of the domain. Use (a), (e).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Check both image endpoints and the order of the affine map.
- **(b) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `4*x**2 - 16*x - 20`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-2, -1), Interval.Lopen(5, 8)), Interval.open(-1, 5))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) derivative** · 依赖 b。Differentiate the polynomial term by term. 结果 `8*x - 16`。证据 · Verify each coefficient using the power rule.
- **(f) stationary** · 依赖 a, e。Find the zeros of the derivative strictly between the boundaries. 结果 `{2}`。证据 · Check every root of the affine derivative and exclude endpoints.

### 设计档 9 · `cedd6bdf45d9`

**教学技能及来源定位** · function-domain (U1.F.1), composition (U34.A.3), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), power-rule (U2.C.4), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1)。

```text
Let f(x) = (x - 7)^2 - 36 for x in [-1, 19].
Let g(x) = 2*x + 3 for x in [-4, 10].
Define h = f composed with g.
(a) Determine the admissible inputs of h.
(b) Expand the formula for h(x).
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
(e) Differentiate h with respect to x. Use (b).
(f) Locate the stationary inputs in the interior of the domain. Use (a), (e).
(g) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (f).
(h) Give the exact range of h. Use (g).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Check both image endpoints and the order of the affine map.
- **(b) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `4*x**2 - 16*x - 20`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-2, -1), Interval.Lopen(5, 8)), Interval.open(-1, 5))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) derivative** · 依赖 b。Differentiate the polynomial term by term. 结果 `8*x - 16`。证据 · Verify each coefficient using the power rule.
- **(f) stationary** · 依赖 a, e。Find the zeros of the derivative strictly between the boundaries. 结果 `{2}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(g) extrema** · 依赖 f。Compare the candidate (input, value) pairs ((-2, 28), (2, -36), (8, 108)). 结果 `(-36, 108)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(h) range** · 依赖 g。Use the attained extreme values and continuity between them. 结果 `Interval(-36, 108)`。证据 · The intermediate value theorem fills the closed interval between these values.

### 设计档 10 · `60780c5597f4`

**教学技能及来源定位** · function-domain (U1.F.1), composition (U34.A.3), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), power-rule (U2.C.4), stationary-points (U2.C.5), closed-extremum (U34.C.5), function-range (U1.F.1), parameter-case (U34.A.5)。

```text
Let f(x) = (x - 7)^2 - 36 for x in [-1, 19].
Let g(x) = 2*x + 3 for x in [-4, 10].
Define h = f composed with g.
(a) Determine the admissible inputs of h.
(b) Expand the formula for h(x).
(c) Find all zeros of h on its admissible domain. Use (a), (b).
(d) Give the intervals on which h is positive or negative. Use (c).
(e) Differentiate h with respect to x. Use (b).
(f) Locate the stationary inputs in the interior of the domain. Use (a), (e).
(g) Compare the stationary values with the boundary values and find the absolute minimum and maximum. Use (f).
(h) Give the exact range of h. Use (g).
(i) Classify the real values of k by the number of solutions to h(x) = k on the admissible domain. Use (h).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-2, 8)`。证据 · Check both image endpoints and the order of the affine map.
- **(b) compose** · 依赖 题面条件。Substitute the inner rule into the outer rule, then expand. 结果 `4*x**2 - 16*x - 20`。证据 · Expand and compare coefficient by coefficient with f(g(x)).
- **(c) roots** · 依赖 a, b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{-1, 5}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(d) sign** · 依赖 c。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-2, -1), Interval.Lopen(5, 8)), Interval.open(-1, 5))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(e) derivative** · 依赖 b。Differentiate the polynomial term by term. 结果 `8*x - 16`。证据 · Verify each coefficient using the power rule.
- **(f) stationary** · 依赖 a, e。Find the zeros of the derivative strictly between the boundaries. 结果 `{2}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(g) extrema** · 依赖 f。Compare the candidate (input, value) pairs ((-2, 28), (2, -36), (8, 108)). 结果 `(-36, 108)`。证据 · A continuous polynomial on a closed interval attains extrema at an endpoint or stationary input.
- **(h) range** · 依赖 g。Use the attained extreme values and continuity between them. 结果 `Interval(-36, 108)`。证据 · The intermediate value theorem fills the closed interval between these values.
- **(i) parameter** · 依赖 h。Split at the vertex. The endpoint and turning heights are ((-2, 28), (2, -36), (8, 108)). Count one preimage per monotone branch, counting a shared turning point only once. 结果 `((Interval.open(-oo, -36), 0), ({-36}, 1), (Interval.open(-36, 28), 2), ({28}, 2), (Interval.open(28, 108), 1), ({108}, 1), (Interval.open(108, oo), 0))`。证据 · Cross-check every open height band and exact boundary using the domain-filtered equation f(x)=k. Counts are constant within open bands because no endpoint or turning height is crossed.

## Interpret and control a rate model

### 设计档 1 · `dd52ec171fe4`

**教学技能及来源定位** · power-rule (U2.C.4)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
(a) Differentiate f with respect to x.
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.

### 设计档 3 · `94dc1ef69b5f`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), tangent-line (U34.C.4)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
The tangent input is x = 2.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Find the tangent to y = f(x) at the stated input. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 6)`。证据 · Read the stated closed interval.
- **(c) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = 2. 结果 `6*x - 12`。证据 · The function minus the tangent has a double zero at the contact input.

### 设计档 5 · `ee6bce6fa5b5`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), tangent-line (U34.C.4), definite-integral (U34.C.8)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
The tangent input is x = 2.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Find the tangent to y = f(x) at the stated input. Use (a), (b).
(d) Find the signed integral of f over its admissible domain. Use (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 6)`。证据 · Read the stated closed interval.
- **(c) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = 2. 结果 `6*x - 12`。证据 · The function minus the tangent has a double zero at the contact input.
- **(d) integral** · 依赖 b。Evaluate [x**3 - 3*x**2] at 6 and -1 and subtract. 结果 `112`。证据 · Differentiate the antiderivative to recover the integrand.

### 设计档 7 · `db1269e1951b`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), tangent-line (U34.C.4), definite-integral (U34.C.8), stationary-points (U2.C.5)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
The tangent input is x = 2.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Find the tangent to y = f(x) at the stated input. Use (a), (b).
(d) Find the signed integral of f over its admissible domain. Use (b).
(e) Locate the stationary inputs in the interior of the domain. Use (a), (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 6)`。证据 · Read the stated closed interval.
- **(c) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = 2. 结果 `6*x - 12`。证据 · The function minus the tangent has a double zero at the contact input.
- **(d) integral** · 依赖 b。Evaluate [x**3 - 3*x**2] at 6 and -1 and subtract. 结果 `112`。证据 · Differentiate the antiderivative to recover the integrand.
- **(e) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{1}`。证据 · Check every root of the affine derivative and exclude endpoints.

### 设计档 9 · `9edf71c3b388`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), tangent-line (U34.C.4), definite-integral (U34.C.8), stationary-points (U2.C.5), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), area-between (U34.C.10)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
The tangent input is x = 2.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Find the tangent to y = f(x) at the stated input. Use (a), (b).
(d) Find the signed integral of f over its admissible domain. Use (b).
(e) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(f) Find all zeros of f on its admissible domain. Use (b).
(g) Give the intervals on which f is positive or negative. Use (f).
(h) Find the signed integral on each interval between consecutive zeros and endpoints. Use (g).
(i) Find the geometric area between f and the horizontal axis over its admissible domain. Use (d), (h).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 6)`。证据 · Read the stated closed interval.
- **(c) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = 2. 结果 `6*x - 12`。证据 · The function minus the tangent has a double zero at the contact input.
- **(d) integral** · 依赖 b。Evaluate [x**3 - 3*x**2] at 6 and -1 and subtract. 结果 `112`。证据 · Differentiate the antiderivative to recover the integrand.
- **(e) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{1}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(f) roots** · 依赖 b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 2}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(g) sign** · 依赖 f。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(2, 6)), Interval.open(0, 2))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(h) partition** · 依赖 g。Split at (-1, 0, 2, 6) and subtract antiderivative values on each segment. 结果 `(4, -4, 112)`。证据 · Each interval has fixed sign; verify the contribution against the midpoint sign.
- **(i) area** · 依赖 d, h。Sum the magnitudes of the verified signed contributions (4, -4, 112). 结果 `120`。证据 · Check the sign partition and that split integrals sum to the original signed integral.

### 设计档 10 · `ddde4e6a2767`

**教学技能及来源定位** · power-rule (U2.C.4), function-domain (U1.F.1), tangent-line (U34.C.4), definite-integral (U34.C.8), stationary-points (U2.C.5), solve-quadratic (U1.A.7), equation-on-domain (U34.A.4), area-between (U34.C.10), definite-integral (U34.C.9)。

```text
Let f(x) = 3*(x - 1)^2 - 3 for x in [-1, 6].
The tangent input is x = 2.
(a) Differentiate f with respect to x.
(b) Determine the admissible inputs of f.
(c) Find the tangent to y = f(x) at the stated input. Use (a), (b).
(d) Find the signed integral of f over its admissible domain. Use (b).
(e) Locate the stationary inputs in the interior of the domain. Use (a), (b).
(f) Find all zeros of f on its admissible domain. Use (b).
(g) Give the intervals on which f is positive or negative. Use (f).
(h) Find the signed integral on each interval between consecutive zeros and endpoints. Use (g).
(i) Find the geometric area between f and the horizontal axis over its admissible domain. Use (d), (h).
(j) Find the constant c such that f(x) + c has signed integral zero over the admissible domain. Use (d).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) derivative** · 依赖 题面条件。Differentiate the polynomial term by term. 结果 `6*x - 6`。证据 · Verify each coefficient using the power rule.
- **(b) domain** · 依赖 题面条件。Intersect the inner domain with the affine preimage of the outer domain. 结果 `Interval(-1, 6)`。证据 · Read the stated closed interval.
- **(c) tangent** · 依赖 a, b。Use the value 0 and slope 6 at x = 2. 结果 `6*x - 12`。证据 · The function minus the tangent has a double zero at the contact input.
- **(d) integral** · 依赖 b。Evaluate [x**3 - 3*x**2] at 6 and -1 and subtract. 结果 `112`。证据 · Differentiate the antiderivative to recover the integrand.
- **(e) stationary** · 依赖 a, b。Find the zeros of the derivative strictly between the boundaries. 结果 `{1}`。证据 · Check every root of the affine derivative and exclude endpoints.
- **(f) roots** · 依赖 b。Solve the polynomial equation and retain the roots in the closed domain. 结果 `{0, 2}`。证据 · Compare the domain-filtered algebraic roots with the CAS solution set.
- **(g) sign** · 依赖 f。Test each zero-separated interval, preserving the endpoints. 结果 `(Union(Interval.Ropen(-1, 0), Interval.Lopen(2, 6)), Interval.open(0, 2))`。证据 · Verify that positive, negative and zero subsets partition the displayed domain.
- **(h) partition** · 依赖 g。Split at (-1, 0, 2, 6) and subtract antiderivative values on each segment. 结果 `(4, -4, 112)`。证据 · Each interval has fixed sign; verify the contribution against the midpoint sign.
- **(i) area** · 依赖 d, h。Sum the magnitudes of the verified signed contributions (4, -4, 112). 结果 `120`。证据 · Check the sign partition and that split integrals sum to the original signed integral.
- **(j) balance** · 依赖 d。Use integral(f+c) = 112 + (7)c and solve for zero. 结果 `-16`。证据 · Substitute the constant back. A nonzero interval length establishes uniqueness.

## Reason about a binomial distribution

### 设计档 1 · `15bca43a7fc9`

**教学技能及来源定位** · random-variable (U34.P.3)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.

### 设计档 3 · `78f535a462d3`

**教学技能及来源定位** · random-variable (U34.P.3), binomial-event (U34.P.7)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
(b) Find the probability of the target event. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.
- **(b) probability** · 依赖 a。Sum the weights for counts 7 through 7. 结果 `16384/78125`。证据 · Enumerate all binary outcomes and agree with the closed-form binomial masses.

### 设计档 5 · `fd56a89c5334`

**教学技能及来源定位** · random-variable (U34.P.3), binomial-event (U34.P.7), conditional-event (U2.P.3)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
(b) Find the probability of the target event. Use (a).
(c) Find the probability of the target event given the stated condition. Use (b).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.
- **(b) probability** · 依赖 a。Sum the weights for counts 7 through 7. 结果 `16384/78125`。证据 · Enumerate all binary outcomes and agree with the closed-form binomial masses.
- **(c) conditional** · 依赖 b。The target event implies the condition. Divide its mass by P(X ≥ 4) = 15104/15625. 结果 `64/295`。证据 · Intersect the two finite count sets and re-sum their outcome weights.

### 设计档 7 · `4b79b45bebb0`

**教学技能及来源定位** · random-variable (U34.P.3), binomial-event (U34.P.7), conditional-event (U2.P.3), discrete-variance (U34.P.4)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
(b) Find the probability of the target event. Use (a).
(c) Find the probability of the target event given the stated condition. Use (b).
(d) Find the variance of X. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.
- **(b) probability** · 依赖 a。Sum the weights for counts 7 through 7. 结果 `16384/78125`。证据 · Enumerate all binary outcomes and agree with the closed-form binomial masses.
- **(c) conditional** · 依赖 b。The target event implies the condition. Divide its mass by P(X ≥ 4) = 15104/15625. 结果 `64/295`。证据 · Intersect the two finite count sets and re-sum their outcome weights.
- **(d) variance** · 依赖 a。Compute the sum of squared deviations weighted by their probabilities. 结果 `28/25`。证据 · Check against independent Bernoulli variance additivity.

### 设计档 9 · `0a8893f5658d`

**教学技能及来源定位** · random-variable (U34.P.3), binomial-event (U34.P.7), conditional-event (U2.P.3), discrete-variance (U34.P.4)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
(b) Find the probability of the target event. Use (a).
(c) Find the probability of the target event given the stated condition. Use (b).
(d) Find the variance of X. Use (a).
(e) Find the variance of X given the stated condition. Use (c).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.
- **(b) probability** · 依赖 a。Sum the weights for counts 7 through 7. 结果 `16384/78125`。证据 · Enumerate all binary outcomes and agree with the closed-form binomial masses.
- **(c) conditional** · 依赖 b。The target event implies the condition. Divide its mass by P(X ≥ 4) = 15104/15625. 结果 `64/295`。证据 · Intersect the two finite count sets and re-sum their outcome weights.
- **(d) variance** · 依赖 a。Compute the sum of squared deviations weighted by their probabilities. 结果 `28/25`。证据 · Check against independent Bernoulli variance additivity.
- **(e) conditional-variance** · 依赖 c。Renormalize the surviving outcome weights and calculate the centred second moment. 结果 `15372/17405`。证据 · Check again by subtracting the squared conditional mean from the second moment.

### 设计档 10 · `ba2dc5c7e124`

**教学技能及来源定位** · random-variable (U34.P.3), binomial-event (U34.P.7), conditional-event (U2.P.3), discrete-variance (U34.P.4)。

```text
X counts successes in 7 independent trials with success probability 4/5.
The target event is X >= 7. The condition is X >= 4.
(a) Construct the exact probability mass table for X.
(b) Find the probability of the target event. Use (a).
(c) Find the probability of the target event given the stated condition. Use (b).
(d) Find the variance of X. Use (a).
(e) Find the variance of X given the stated condition. Use (c).
(f) Find the smallest count k from 0 to N + 1 for which P(X >= k) is at most 1/5, where N is the number of trials. Use (a).
```

**数学状态** · LOCALLY VERIFIED。语义 EQUIVALENT。

- **(a) weights** · 依赖 题面条件。Group the weighted binary outcomes by success count. 结果 `((0, 1/78125), (1, 28/78125), (2, 336/78125), (3, 448/15625), (4, 1792/15625), (5, 21504/78125), (6, 28672/78125), (7, 16384/78125))`。证据 · Check normalization and compare with the binomial mass formula.
- **(b) probability** · 依赖 a。Sum the weights for counts 7 through 7. 结果 `16384/78125`。证据 · Enumerate all binary outcomes and agree with the closed-form binomial masses.
- **(c) conditional** · 依赖 b。The target event implies the condition. Divide its mass by P(X ≥ 4) = 15104/15625. 结果 `64/295`。证据 · Intersect the two finite count sets and re-sum their outcome weights.
- **(d) variance** · 依赖 a。Compute the sum of squared deviations weighted by their probabilities. 结果 `28/25`。证据 · Check against independent Bernoulli variance additivity.
- **(e) conditional-variance** · 依赖 c。Renormalize the surviving outcome weights and calculate the centred second moment. 结果 `15372/17405`。证据 · Check again by subtracting the squared conditional mean from the second moment.
- **(f) threshold** · 依赖 a。Compare descending tail masses against the risk ceiling. 结果 `8`。证据 · Check the selected count and its predecessor; all earlier tails have at least that mass.
