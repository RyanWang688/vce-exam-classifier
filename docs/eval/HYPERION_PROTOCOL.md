# HYPERION 预登记：跨排版泛化基准 HB1

日期 2026-12-14。生产状态 **HOLD**。本文件在任何引擎版本运行 HB1 之前提交。

## 1. 要回答的问题

APEX 的 A1–A3 在 ATHENA 两份卷上把整题正确从 23/33 提到 33/33，但：

- 这两份卷参与了开发；
- 分段函数和根号两项修复在 Dev 上没有触发。

所以我们不知道这些机制是**理解了数学结构**，还是**拟合了 Typst + New Computer Modern Math 这一种排法**。

HB1 用同一份数学内容的多种合法排版来区分这两种可能。

## 2. 材料

- 生成器 `tools/hyperion/make_bench.py`；评分 `tools/hyperion/score_bench.py`。
- 15 个结构模板 × 2 个随机种子（参数随机）× 4 种排版 = 120 道题，8 份文档。
- 4 种排版：

| 代号 | 排版工具 | 数学字体 | 正文字体 | 分值位置 |
|---|---|---|---|---|
| T-ncm-libertinus | Typst | New Computer Modern Math | Libertinus Serif | 小问首行右侧（与 ATHENA 相同，**已调优**） |
| T-cambria | Typst | Cambria Math | Cambria | 小问末行行尾 |
| T-ncm-times | Typst | New Computer Modern Math | Times New Roman | 括号内跟在正文后 |
| W-omml | Word（python-docx 写 OMML） | Cambria Math（Word 默认） | Calibri | 括号内跟在正文后 |

- 结构模板：
  - 两行、三行分段函数；
  - 根号里的分数、分子是根号的分数、嵌套分数；
  - 行内公式后的句子边界；
  - 正文里含 sin/cos/log/tan 字母串的单词；
  - 分值在首行的多行小问；
  - 跨页的 "Question N (continued)"；
  - 2×2 矩阵、高括号、带上下限的积分、指数里的分数。
- **反例**：
  - 集合 `{x ∈ R : x > a}`：花括号，但不是分段函数；
  - "i.e. its length"：句号加空格，但后面是小写，不是句子边界。
- 文档在冻结的三个版本（`b1e98fe`、`4adfe9b`、`7ac82d5`）之后生成，没有任何版本针对 HB1 调整过。
- `manifest.json` 的 sha256 前缀 `b590303c04c63c1d`；`score_bench.py` 的 sha256 前缀 `54ccc9d8e6bdbf1e`。
- 材料是自己生成的合成卷，不属于 Split v4，也不涉及封存资料。

## 3. 指标（每道题）

| 指标 | 含义 |
|---|---|
| structure | 预先写好的结构检查全部通过：必须有的规范化 TeX 片段、不该有的片段、分段行数、带空格的短语、小问归属 |
| alnum | 题干加小问的字母数字多重集合与参照相同：没有静默丢失，也没有虚构 |
| whole | structure 和 alnum 同时通过 |

- 没有输出的题三项都算失败，不跳过。

## 4. 判读规则（事先确定）

- **泛化**：一个机制在已调优排版（T-ncm-libertinus）上有效，在另外三种排版上也有效。
- **拟合**：只在已调优排版上有效。
- 反例上的失败算误触发，单独报告。
- 评分器是机械的，可能有规范化方面的误判（排版方言不同）。每一类失败至少看 1 个原始输出：
  - 确认是规范化误判的，**只能**在评分器上修正，三个版本同时重算，并记录修正；
  - 引擎修复不得在本基准上调参。任何之后的引擎改动都要在新种子（种子 3 起）上重新评估，种子 1、2 视为已用过的开发集。

## 5. 回滚

只新增工具与文档，不改引擎；`git revert` 本提交即可。
