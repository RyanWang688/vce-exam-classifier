# ORACLE III · P1 Examination Grammar

从 `23a27b0e8619f5a85acc0ef7c534bf86544c4ac1` 开始。本检查点的 Git 提交含冻结挑战协议、查询代码和汇总。公式、选项原文、原卷图像及题目标识映射只在本地。生产 HOLD。

| 指标 | ORACLE II | ORACLE III 本检查点 |
|---|---:|---:|
| 原冻结队列 / 视觉队列 | 150 / 100 | 150 / 100，共 209 个不同键 |
| 深读机制，两个队列并集 | 6 | 15，增加 9 |
| 原冻结 150 队列内深读 | 4，经本轮交集清查 | 13/150 |
| 视觉角色判定 | 6 个 ORACLE II 核读 | 15/100，余 85 UNKNOWN |
| 逐字段有判决记录 | 0 份完整字段表 | 9/150 道，共 63 格。50 一致，3 不一致，10 UNKNOWN |
| 七个字段均已判定的题 | 0 | 1/150。存在裁图差错 |
| 独立教师评审 | 0 | 0，BLOCKED |

按 Exam 1 / Exam 2 A / Exam 2 B，原队列 42/84/24，机制深读 5/4/4。Exam 1 的已读样例包含可由代数完整恢复、图用作作答或辅助的任务。Exam 2 A 观察到由图像坐标逆映射、链式查表和约束极值形成的选择题；选项具体形成历史通常 UNKNOWN。Exam 2 B 观察到模型切换、累积依赖及局部–全局数学表示转换。小样本结果不用于推断总体比例。

官方索引将 2023 NHT 放在上一课程设计档案。保留冻结的 150 道不换题，校正轮廓分母为 123 道现行和 27 道历史课程，其中各模式历史数为 8/14/5。新版整卷只应采用已确认现行设计的匹配证据。 [VCAA 课程版本分区](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)

G02 经原页判读是专供作答的坐标轴，TITAN 矩形不覆盖横轴左段。最小复现使用固定 base74 的该题首个图域边界，按页面宽度从千分比投影，与同页横轴范围比对。影响为视觉作答完整性，数学规则仍可重建。G04 和 G06 原页属于选择题，提取缺 section，影响模式标签完整性。参见 [TITAN 问题账本](ORACLE-II-titan-issues.md)。

Grammar 使用 Split v4 原始字节指纹与官方 Dev 许可清单；将缓存观察、原页字段判定、研究者机制解释、独立审核分开。尚未核读的字段保持 UNKNOWN。相同输入生成相同 JSON 指纹，版本快照不覆盖。局部 9 道原件重新核图，未重扫历史库。索引构建及导出实测约 0.19 秒，付费调用 0。

```powershell
$env:PYTHONPATH=(Resolve-Path pie/src).Path
$ii=Join-Path $env:TEMP 'athena-oracle-ii'
$iii=Join-Path $env:TEMP 'athena-oracle-iii'
python -B -m vce_pie.oracle.grammar build tools/corpus/split-2026-12-01-v4.json "$ii/reconstruction-private.json" "$ii/semantic-samples-private.json" docs/pie/reports/ORACLE-III-inherited-mechanisms.json "$iii/grammar" --revisions "$iii/field-revisions-private.json"
python -B -m vce_pie.oracle.grammar query <private-snapshot.json> --mode 'Exam 2 / A' --cohort audit
```

下一检查点将公开可组合运算与私有考试档案分离，实现学生题面独立解析及数学推理。 [汇总](ORACLE-III-grammar-metrics.json) · [冻结协议](ORACLE-III-challenge-protocol.md)
