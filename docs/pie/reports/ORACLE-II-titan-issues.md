# ORACLE II · TITAN 问题账本

原件受 Split v4 Dev 本地研究许可约束。下列 ID 和原题定位一一对应，定位记录留本机 `%TEMP%/athena-oracle-ii/semantic-samples-private.json`。TITAN base74 提交 `100c8b9ae97dc82f4016ae9f76ea69b90775cb5a`。本检查点仅记录问题。

| ID | 模式 | PDF 原页与已冻提取的差异 | 对论证的影响 | 状态 |
|---|---|---|---|---|
| S2 | 现行 Exam 2 B main | 三页可读扫描，原生文本为空；TITAN 的 OCR 改变多处函数字符、定义域和值，小问和分值仍可辨。 | 使用已提取条件可能改变极值拟合和后续估计。 | FAILED（数学忠实度） |
| S6 | 现行 Exam 2 A main | 原页能看到原图和四幅候选图，TITAN 题干的函数输入已错识，输出有三个图域；完整候选区对应关系待复核。 | 不可根据提取文本复原横坐标映射或保证选项完整。 | FAILED（数学忠实度），区域 PARTIAL |
| A30 | 现行 Exam 2 A | 30 个 section 字段为空的分层样本，21 个有原页选择块。 | 考试模式聚合需记录推断依据。 | PARTIAL |
| V20 | 视觉候选 | 100 道中 20 道至少有一处区域缺少原生图形支持。 | 需要完整原页目视确认图域归属及角色。 | PARTIAL |
