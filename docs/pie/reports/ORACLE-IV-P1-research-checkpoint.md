# ORACLE IV · P1 原页增量研究与机制查询

基线为 ORACLE III 的 22/150 深读、24/100 视觉角色和 18 道逐字段对照。本检查点复用冻结队列、内容指纹及原件审查包，再核读 8 道不同题目。3 道 Exam 1、2 道 Exam 2 A、3 道 Exam 2 B。均归现行官方课程档案。上一课程仍单列。 [原页汇总](ORACLE-IV-grammar-metrics.json)

| 模式 | 累计深读 / 冻结队列 | 累计视觉角色 / 分层分母 |
|---|---:|---:|
| Exam 1 | 11/42 | 11/23 |
| Exam 2 A | 9/84 | 10/42 |
| Exam 2 B | 10/24 | 11/35 |

累计冻结队列深读 **30/150**，跨两个队列深读 32 道，视觉角色 **32/100**。26 道有逐字段检查，182 格中 138 一致、17 不一致、25 UNKNOWN、2 不适用。七字段均可判定 4 道，包含存在差错者。深读和字段核查未达到原目标，独立人工评审为 0。

Exam 1 的新样本把表格权重与题干中的概率分开，并在参数多解之后指定后续分支。Exam 2 A 的图表对照需要按纵轴读取权重并判断加权中心。三角变换错误会形成相位及中心线型候选。Exam 2 B 的素材显示局部技术如何沿多问重新组合，包括先由图恢复外函数性质、后引入解析内函数，以及给出可用近似量以免误差在后问继续传播。实际命题者选用特定错误候选的意图仍为研究判断。

源页标注和研究者判断进入私有 v1 指纹快照。额外公开的是无题干、公式或原图的机制边，以及按考试形式、课程、家族、图表和认知操作的查询入口，供规划器直接调用。命题库尚未覆盖分母里的所有样本。付费调用 0，本次只读经验证的 8 道增量原页。

```powershell
python -B pie/tools/prepare_oracle_iii_reviews.py <split> <bank> <originals> <cache> <seed> <private-out> --prior <field-revisions-v2-private.json> --prefix J
python -B -m vce_pie.oracle.grammar build <split> <cache> <seed> <inherited> <private-out> --revisions <field-revisions-v3-private.json>
```
