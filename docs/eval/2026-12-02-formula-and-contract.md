# 公式瓶颈审计与跨引擎数据契约（第 45 轮）

数据：`r45`（代码 `586b33c`，清单 v4），开发集 504 份 VCE 试卷（审计）、开发 + 验证 611 份（契约导出）。
工具：`tools/corpus/formula_audit.py`、`export_contract.py`、`contract_compat.py`。原始题目文字和裁图只在本机。

## 1. formula-unparsed 根因审计（开发集）

8,943 道 VCE 试卷题，含公式 7,673 道；有公式问题信号的 1,899 道（21.2%）。每个信号来自解析器里一个具体的检测点，归到下表的根因类。**这些是信号，不是确认的错误**，真实比例看第 2 节。完整分布（出版方、格式、年代、文字来源）见 `2026-12-02-formula-audit-dev.md`。

| 根因类（检测点） | 题数 | 对应你列的类别 |
|---|---:|---|
| fraction_structure_lost：没用上的短横线上下都有字 | 691 | 分数结构丢失（启发式，见第 2 节：常是别的原因） |
| ocr_image_formula：公式由 OCR 字形重建 | 636 | OCR 数学符号 |
| script_structure_uncertain：上下标字形没有对应字符 | 437 | 上下标空间结构 |
| ocr_no_math_structure：扫描路径只有 OCR 文字 | 402 | OCR / 扫描件 |
| glyph_mapping_error：字体字形没有 Unicode 映射 | 290 | PDF 字形映射 / 特殊数学字体 |
| latex_replacement_glyph：输出里有替换字符（独立检查） | 289 | 同上（与上一类重叠 199 题） |
| latex_unbalanced_brace：花括号不配对（独立检查） | 138 | LaTeX 序列化 |
| vertical_bar_structure：没用上的竖线 | 134 | 绝对值、条件概率、行列式结构 |
| latex_serialisation_error：LaTeX 渲染失败 | 130 | LaTeX 序列化 |
| delimiter_pairing：拉长的括号配不上 | 103 | 矩阵、分段函数阅读顺序 |
| radical_extent_uncertain：根号范围不确定 | 37 | 根号结构 |
| not_a_formula_problem：“题号是推断的” | 26 | **评估误判**：结构备注被记成了公式问题 |

文字来源：文字版 PDF 1,289 题、OCR 933 题、混合 67 题（开发 + 验证）。Word 只有 7 题（花括号）。

## 2. 人工抽查（看裁图对照提取结果）

每类随机抽 4 题，共 49 题（本机 `fsample/`）。已看的几例说明**检测点的名字不等于真正的原因**：

| 例子 | 检测点 | 实际原因 | 严重度 |
|---|---|---|---|
| 2019 TWM Exam 2 A15 | 分数结构丢失 | 向量下波浪线（i~、j~）在版面上自成一行，把正文字母拉走（“elocity”“he body”），向量变成乱码箭头；选项里的分数其实都对 | 严重：条件残缺 |
| 2019 Triumph A Exam 2 B3 | 分数结构丢失 | LaTeX 排版的 PDF，Computer Modern 数学扩展字体（大括号分段）和符号字体（≤）没有映射：分段函数变成 “8✓◆ ><1 ... 1�x�3”，1/9 丢失 | 严重：定义域和函数错误 |
| VCAA 2011 MM CAS 2 Q22 | 字形映射错误 | 字体编码整体偏移 29（“7KH H[SUHVVLRQ” = “The expression”），可确定性还原；公式本身正确 | 中：文字不可读，数学正确 |
| NEAP 2018 Exam 2 A8 | 扫描路径无公式结构 | 扫描件自带的 OCR 文字层被当成原生文字：x² 读成 x2，∞ 读成 co | 严重：上标和无穷丢失 |

全部 49 题的逐题判断（真错误 / 误报 / 原因）是下一步工作，完成后给每类算真实错误率和置信区间。

### 可推广的根因（按影响面排序，作为下一轮任务）

1. **数学字体没有 Unicode 映射**：除 SACE（不支持）外，主要是 SymbolMT（Insight、NEAP）、Cambria Math（Engage）、MT Extra（MAV）和 TeX 的 CM 字体（Triumph 等 LaTeX 排版的卷子）。这些字体的编码是公开固定的，可以建字形名 / 编码到 Unicode 的映射表，一次修好一类卷子，而不是逐卷打补丁。
2. **扫描件自带的 OCR 文字层**被当成可靠的原生文字：应检测（页面主体是图像 + 隐形文字）并改走 OCR 路径或降低置信度。
3. **向量下波浪线**等二维装饰把正文行拆散：行合并时要识别这种附属符号。
4. **字体编码偏移**（VCAA 2011，4 份 40 题）：检测常见词偏移后还原。

## 3. 数据契约 question-record v1.1（`contracts/question-record.v1.schema.json`）

- v1.1 只增加字段：`formulas[]`（每个公式的 ID、所在小问、提取原样 LaTeX、规范化 LaTeX、来源、结构检查、标记）和 `admission`（用途分级）。原样 LaTeX 不被规范化结果覆盖。
- **还没有的**：每个公式的原始字形序列、Word 原始 OMML、页面坐标（目前只有题级裁图区域）、结构化数学表示（由 Codex CanonicalMathIR 产生）。契约里明确写 `raw_source: "none"`，不伪造。
- 开发 + 验证导出：10,893 题、90,936 个公式，其中 2,904 个结构检查不通过；分级 structure_verified 7,687、extracted 3,119、archive 87。

### 分级准入

| 层级 | 谁能认定 | 条件 |
|---|---|---|
| archive | 解析器 | 有题号，没有可用正文 |
| extracted | 解析器 | 有正文和图像，但有提取标记，或来自 OCR |
| structure_verified | 解析器（上限） | 没有任何提取标记，文字层 / Word 来源，公式结构检查通过，分值一致 |
| semantics_verified | Codex MIE | CanonicalMathIR 解析和验证通过 |
| answer_verified | 答案 / 评分标准对照后 | — |
| teacher_approved | 老师 | — |

与 MIE `QualityTier` 的映射写在契约里：解析器能给出的最高层级在 MIE 里仍是 `raw_parsed`，等 MIE 语义验证后才到 `auto_verified`。验证集记录只能用于评估，不能进正式 RAG 索引或命题参考；holdout、blind_vcaa、blind_itute 导出脚本直接拒绝。

## 4. 跨引擎兼容测试（`contract_compat.py`，用 MIE 自己的解释器、内存中、不写 MIE 仓库）

| 检查 | 结果 |
|---|---|
| 1. 全部记录能转换并被 MIE 接收 | PASS 10,893 / 10,893 |
| 2. 封存集合被 MIE 拒绝 | PASS（DatasetLeakageError） |
| 3. 我方标记的记录 MIE 不会放行 | PASS |
| 4. LaTeX 损坏判断一致 | PASS（修正后）；最初 39 题 MIE 能看出花括号 / 分隔符损坏而我方没标，已在导出端加独立的整题结构检查 |

我方多标、MIE 看不出的 1,731 题是预期的：分数丢失、OCR、字形映射这些问题 LaTeX 语法检查看不出来。

## 5. 错误归属（A–G）

| 发现 | 归属 | 负责模块 | 验收测试 |
|---|---|---|---|
| 数学字体没有映射（Symbol、MT Extra、Cambria Math、CM） | A 原始公式提取 | 解析器 PDF 字形层 | 回归卷 + 公式审计该类下降 |
| 扫描件自带 OCR 层被当原生文字 | A | 解析器输入分类 | 审计 ocr_no_math_structure 的文字版部分 |
| 向量波浪线拆行、大括号配对失败 | B 结构转换 | 解析器版面重建 | 回归卷 |
| 输出花括号不配对而未标记（39 题） | B（检测缺口） | 导出门禁 | 兼容测试第 4 项（已通过） |
| “题号是推断的”记在公式问题里 | G 评估 / 标记误判 | 解析器标记 | 审计里该类为 0 |
| MIE 去重把不同题判成 template_clone（9,350 道开发题里 7,969 道被当重复） | D/C：MIE 数据层，不是我方数据问题 | **Codex** `mie.data.dedupe.QuestionDeduplicator`（skeleton_threshold 0.72） | 复现：同一批记录里“A graph of y=f(x) is shown below” 与 “Find all values of a for which ∫…” 被判为模板克隆（skeleton 0.82） |
| MIE 对所有解析器记录报 missing_answers | 预期：解析器不提供答案 | 答案对齐（后续） | — |

我方没有修改 Codex 仓库；去重问题只记录并转交。
