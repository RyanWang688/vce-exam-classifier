# 112 题原文保真审查规程（第 48 轮，审查开始前定稿，审查期间不改）

## 固定的对象

- 代码：冻结工作树 `f301a25` 的 dev+val 全量运行（`D:\workshop\vce-bank\base48`），运行 ID 与完整性见其 `_run.json`。
- 样本：`tools/corpus/fidelity_sample.py --seed 4601 --representative 40 --per-stratum 9`，从 dev 的“无警告且含公式”的题目中抽：
  - 代表组 40 题：均匀随机，用来估计无警告题的总体静默错误率；
  - 定向组 72 题：6 类高风险结构（分数、积分、向量、复数 / 共轭、矩阵 / 分段、多字符上下标）各 9 题（只取文字层来源），加 OCR 来源 9 题、Word 来源 9 题；
  - 两组不重叠（同一题只抽一次）。清单写入 `tests/groundtruth/fidelity-sample-r48.json`（只含卷名、题号、分层，不含题目内容）。
- 计分：本审查是人工逐题对照，不用 `score_formulas.py`；审查期间不修改解析器、计分器和清单。发现的问题只记录，不在审查中修。

## 证据

- 主要证据是**原卷页面**：PDF 题目按解析器裁图区域所在的页渲染（130 dpi，整页宽，红框是本题区域、灰框是其他题），能看到裁图外漏掉的内容；Word 题目用 Word 本身导出的 PDF 页面。
- 解析器的输出只作为被审对象，不作为证据。
- 证据充分程度：`sufficient`（页面清晰，题目完整可见）、`partial`（部分内容看不清或不在渲染范围）、`insufficient`（无法判断）。

## 每题记录

```
{"id": "F000", "evidence": "sufficient|partial|insufficient",
 "source_formulas": n,            // 原卷本题（含小问）中可辨认的数学表达式个数，按页面上视觉上独立的一段公式计
 "formula_errors": [              // 每个有错的公式一条
   {"kind": "missing|wrong_symbol|scope|limits|script|conjugate_vector|matrix_cases|fraction|radical|foreign|other",
    "severe": true|false,         // 改变了数学：数字、符号、正负、关系、上下限、作用范围导致的不同表达式
    "cause": "R1 OCR|R2 二维|R3 字体|R4 装饰|R5 隐藏OCR层|R6 切分|R7 其他",
    "note": "原卷 vs 输出（短）"}],
 "text_errors": n,                // 非数学文字错误（只计数）
 "marks_ok": true|false,          // 题目和小问分值与原卷一致
 "verdict": "faithful|text_only|formula_error|severe"}
```

## 指标（两组分开报告，绝不合并）

- 题目级错误率：`verdict` 为 formula_error 或 severe 的题 / 本组题数；严重率：severe 的题 / 本组题数。
- 公式级错误率：有错公式数 / 原卷公式数（`source_formulas` 之和）；公式级严重率同理。
- 漏报率：样本全部是“无警告”题，所以本组里每个有错的题都是系统没有报出的错误；漏报率 = 有错题数 / 本组题数（代表组即为无警告题的静默错误率估计）。公式遗漏率 = `missing` 公式数 / 原卷公式数。
- 置信区间：题目级比例用 Wilson 95% 区间；同一份卷的多道题相关，另报按卷聚类后的有效样本数（不同卷数）。
- 定向组只说明高风险结构上的压力表现，不能推到总体。
