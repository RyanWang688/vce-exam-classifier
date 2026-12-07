# ORACLE III · P1 增量原页复审

在初次 P1 检查点 `d3a6997` 的结果上，再按三种模式各审 3 道，全部属于原 150 队列与视觉 100 队列的交集，且未与已读记录重复。本报告所在提交记录第二批代码和证据。18 道新读合计加入 126 个字段观察，其中 98 一致、8 不一致、18 UNKNOWN、2 不适用。3/150 道七字段均能判定，包括提取有差错的题。严格整题忠实仍待全面独立审核。

| 模式 | 机制深读 / 冻结 150 子队列 | 视觉角色 / 视觉子队列 | 第二批机制 |
|---|---:|---:|---|
| Exam 1 | 8/42 | 8/23 | 开域几何优化、对数交点、图像与反导/偶性 |
| Exam 2 A | 7/84 | 8/42 | 查表差函数、双参数尺度的事件计数、线性内层复合 |
| Exam 2 B | 7/24 | 8/35 | 有界拼接与边界、指数及逆函数的参数分区、多项式组合和重根条件 |

累计深读 24 道，其中 22 道属于冻结 150 队列。累计视觉判定 24/100，区分必要、辅助、作答及无图的图像语言。H04 的表格和选项存在扫描 OCR 符号及排序错误。H07 的分段条件从原页所属小问移位到后问。H08 表格内已知信息的提取载体仍 UNKNOWN，保留图域与文本两套证据。 [上游问题记录](ORACLE-II-titan-issues.md)

通过同一冻结 manifest SHA 验证本地原件，复用既有缓存和选择顺序，只重新打开本次所需 Dev 单卷。打印九道审查包约 1.9 秒，付费调用 0。私人解读证据保存于本机，公开汇总可核查。用先前第一轮 `field-revisions-private.json` 去重。

```powershell
$ii=Join-Path $env:TEMP 'athena-oracle-ii'
$iii=Join-Path $env:TEMP 'athena-oracle-iii'
python -B pie/tools/prepare_oracle_iii_reviews.py tools/corpus/split-2026-12-01-v4.json $titanBank $devPdfRoot "$ii/reconstruction-private.json" "$ii/semantic-samples-private.json" "$iii/second-packet" --prior "$iii/field-revisions-private.json"
```

P4 的首轮预检仍基于先前冻结的 15 个粗结构摘要。新复审可用于下一版结构比较。 [累计汇总](ORACLE-III-grammar-second-metrics.json)
