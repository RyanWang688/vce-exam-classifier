# P7 三引擎证据切片（evidence-slice/v1）

状态：**v1.0.0 交付**（接口研究样本，不是生产准入证据）。生产保持 HOLD。

## 1. 是什么、给谁

- TITAN（本仓库的解析器）把一道题从原页到 LaTeX 的全部证据按题导出，供 NEXUS（数学解析与验证）和 ATHENA（真实考试结构研究）各自独立使用、独立测量收益。
- TITAN 只给证据，不做数学语义判断（那是 NEXUS 的事），也不做命题结构判断（那是 ATHENA 的事）。没有修改另外两个引擎的任何代码。
- 和 `question-record/v1` 是伴随关系：`record_id` 相同（`<文档 sha256 前 12 位>:<区或 ->:<题号>`），`question-record` 的字段含义不变。
- Schema：`contracts/evidence-slice.v1.schema.json`。版本规则：v1.x 只加可选字段；改含义就是 v2。切片数据本身另有版本号（`slice.version`，换解析器提交重新导出就是新版本）。

## 2. 选样（20 道）

- 来源：**只用 61 题冻结开发回归集**。这些题在整个研发过程中反复使用，记录里写明 `tuning_status`，不称为未见样本。没用 val，没读封存集，没用 P6 的 60 道（它们留作未调优证据，不拿来做接口研究，免得以后被当成调优样本）。
- 类别按下面的顺序各取 5 道，每道题只用一次：
  1. **abstain（弃权）**：输出里有显式不确定标记 `�`，或者 L3 有弃权单元，或者页面走 OCR、L3 没有建树。
  2. **conflict（证据冲突）**：L3 单元内部冲突（如上下标宿主有对手），或者 L3 的结构和生产输出对同一批来源 ID 的结果不同（`differ`、`old-split`、`old-wide`、`old-dropped-part`、`old-none`），或者上下标挂法不同。
  3. **partial（部分成功）**：P3 / P4 改善过、但整题仍错的题（#5、#21、#23、#29、#31、#32、#40、#54）。
  4. **success（成功）**：P5 时整题正确的 36 道。
- 同一类里，按“能新覆盖多少个还没覆盖的风险标签”从多到少排，再按 61 题编号。风险标签：向量、矩阵、分段、积分、嵌套上下标、显式不确定、图形、扫描、丢失内容节点。
- 判定沿用 61 题的整题口径（题干、小问、选项全部数学和原页一致才是 C），判定人是 Claude，内部复核，不是独立评审。

## 3. 每条记录里有什么

| 字段 | 对应 P7 要求 | 说明 |
|---|---|---|
| `record_id`、`document.sha256`、`question.section/number` | 稳定题目身份 | 同一文档、同一题号就是同一个 ID，与解析器版本无关 |
| `question.regions`、`source_nodes[].geometry_anchor` | 原始来源锚点 | 区域是页高比例；每个原始节点的几何锚点 = 文档哈希 + 页 + 类型 + 框（量化到 1/1000 页），只取决于原文档 |
| `formulas[]` | 数学公式结构 | LaTeX、`occurrence_id`、`content_fingerprint`（规则同 v1.2，`tokens-v1`） |
| `structures[]` | 数学公式结构 | L3 结构树：类型、决定、来源 ID、框、上下标、和生产输出的对照、完整树 |
| `source_nodes[]` | 局部空间证据 | L0：区域内每个字形、轮廓、笔画、横线、根号、括号、斜线、图，带去向（用上 / 有理由排除 / 丢失） |
| `glyph_candidates[]`、`relations` | 字形及关系候选 | 轮廓字形的前五名候选和分差；L1 字号基线角色分歧；L2 上下标挂法分歧 |
| `uncertainty` | 不确定性 | 显式标记数、弃权单元、保留未认字形、丢失内容节点（不含图内节点，图内另计 `dropped_in_figure`）、是否扫描；`missing_information` 四档 |
| `conflicts[]` | 证据冲突 | L3 内部冲突、L3 与生产输出不同、上下标对手、L2 对手 |
| `events[]` | 内容更正和撤销事件 | P2 提交 `2b07c52` → 候选 `217f975`，按 `occurrence_id` 比较：`corrected` / `withdrawn` / `inserted` |
| `dependencies` | 图表依赖 | 题目自带的图（含所属小问）、区域内的图节点、表格里的结构单元、共用题干 |
| `integrity` | 证据完整性 | 文档哈希已核对、每页路线、证据是否完整（OCR 页或对照表被截断时为 false） |
| `verdict` | — | 整题判定、判定依据、判定人、所在提交 |

## 4. 已知限制（照实写，不重建）

- **公式和来源节点没有直接链接**：解析器不保留每个公式的来源框。`formulas[].source_ids` 写 `unavailable`；要从公式找到原始证据，只能经过 `structures[].source_ids`（L3 单元带来源 ID 和 LaTeX）。
- **`occurrence_id` 是“题目区域 + 序号”**：同一题前面多出 / 少掉一个公式，后面的序号会移位，表现为一串 `corrected`。`geometry_anchor` 不受影响，跨版本比较原始证据请用它。
- **`source_nodes[].id`**（如 `p3:g17`）只在同一解析器提交内稳定。
- **L1 / L2 只列分歧**，一致的不列。L3 列出全部单元（一致的 `vs_production = agree`）。
- **扫描页**：L3 不建树（`structure_skipped_scan`），框是 OCR 的近似位置，`missing_information = unassessable`。
- **iartv 2001 E1（#60）**：这份卷走图片路线，解析器用的页码（9–12）在原文件（8 页）里不存在，证据无法落到区域里。记录的证据列表为空，`page_size_pt` 为 null，`evidence_complete = false`，`missing_information = unassessable`，没有补造。
- 区域按页高切，整页宽度：页眉页脚、相邻题的边角内容如果落在区域里，也会出现在 `source_nodes` 里，去向会写明（多数是 `excluded`）。

## 5. 两个下游引擎各自怎么测（建议，由各自引擎执行）

- **NEXUS**：用 `formulas` 和 `structures` 作输入，测数学解析 / 验证的收益；用 `uncertainty` 和 `conflicts` 测“该弃权时弃权”；用 `events` 测证据挂在 `occurrence_id` 上、内容更正后能否发现需要重新确认。整题判定 `verdict` 只是 TITAN 的内部复核，可以作参考标签，不能当 NEXUS 的成绩。
- **ATHENA**：用 `question`（题干、小问层级、分值、区域）、`dependencies`（图、表、共用题干）测真实考试结构研究的收益。
- 两边的成绩都由各自引擎、在各自仓库里测量和报告，TITAN 不代为计算。

## 6. 文件与复现

- 记录含试卷原文，只放在仓库外：`vce-bank/contract/p7-slice-2026-12-11/evidence-slice-v1.0.0.jsonl`。仓库里只有 schema、工具和不含原文的清单 `docs/eval/P7_EVIDENCE_SLICE_MANIFEST.json`（ID、类别、计数、记录文件哈希）。
- 复现：
  1. `tools/corpus/p7-evidence-probe.js` 用 `order-probe.mjs --eval` 在冻结提交上跑 61 题所在的 13 份卷（只读；它只在 L3 页末对照前复制一份 L3 单元，不改任何规则和输出）。
  2. 同样的文本探针在 `2b07c52` 上跑一遍，作为事件的起点。
  3. `tools/corpus/p7_slice.py` 选题、组装、写记录和清单。
  4. `tools/corpus/p7_slice_check.py` 校验 schema 和不变量。
