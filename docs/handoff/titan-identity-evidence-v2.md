# TITAN 身份与证据契约 v2（APEX 提案）

状态：TITAN 侧已实现第 1、3 节的导出字段；第 2 节的题库迁移和第 4 节的生命周期事件**尚未实现**，需要协调确认。生产 HOLD。

## 1. 五层身份（TITAN 只负责前三层）

| 层 | 字段 | 定义 | 由谁负责 | 现状 |
|---|---|---|---|---|
| 物理文件 | `source.file_sha256` | 原始文件字节的 SHA-256 | TITAN | 已有 |
| 出现 | `record_id` | `sha12:section:qN`，卷内同号第 k 次加 `#k`；与 `tools/corpus/export_contract.py` 同一规则 | TITAN | ID1 已实现 |
| 逻辑题候选 | `source_id` | 出版方、年份、标题、类型、Section、题号拼成；卷内第 k 次加 `--k` | TITAN | 已有 |
| 数学语义 | — | 两道题数学上是否等价 | NEXUS | NEXUS 自定 |
| 教学任务 | — | 命题任务、原创性 | ATHENA | ATHENA 自定 |

要点：

- `source_id` 来自**元数据**（文件名、封面），不是数学内容。
  - 它只表示"可能是同一份考试的同一道题"的**候选关联**，不能当作内容相同的证据。
  - 不能据此合并数学内容（用户确认的规则：不能因为文件名相同就合并）。
- 同一份考试的 PDF 和 Word 版本：
  - `file_sha256`、`record_id` 不同，物理上相互独立；
  - `source_id` 相同，逻辑上关联。
  - Dev 上有 26 组这样的文件（ID1 实测）。
- 解析版本由运行清单 `_run.json` 记录：`served_commit` 加上输入文件的 SHA。
  - 一条记录的完整出处是 (`record_id`, `served_commit`, `run_id`)。

## 2. App 题库（未实现，门禁项）

现状：`questions` 表以 `source_id` 为主键（`BANK_TABLES`）。后果：

- 同一份考试的 PDF 和 Word 存进题库时，后存的覆盖先存的；
- 两份试卷的 `question_ids` 指向同一批记录，删掉一份卷会连带删掉另一份卷的题。

提案：

- IndexedDB 升到版本 4，`questions` 改以 `record_id` 为主键；`source_id` 保留，作为逻辑分组的索引。
- 界面按 `source_id` 分组显示，每个来源文件保留自己的文字、证据和截图。
- 迁移要在升级事务里完成，失败整体回滚，迁移前先导出备份。旧记录没有 `record_id` 的，用 `paper_id` + Section + 题号补出。

为什么这一轮不做：这一步会改写用户浏览器里已有的题库数据，属于需要单独验证和确认的数据迁移。

## 3. 题目证据状态 titan-evidence/v1（已实现）

每道导出的题都带 `evidence`：

```json
{"schema": "titan-evidence/v1", "document_sha256": "…", "question": "known_defect",
 "glyphs": "known_defect", "formula": "not_verified", "structure": "not_verified",
 "defects": ["text_layer_replacement_char"], "unseen": []}
```

- 取值只有三种：
  - `known_defect`：引擎发现了错误；
  - `insufficient_evidence`：内容不在文字层，例如截图公式、扫描件；
  - `not_verified`：没发现问题，但**也没有被证实**。
- 引擎**永远不报** confirmed。"没发现错误"不等于"正确"。
- 分层报告：
  - `glyphs`：文字层，是否有 U+FFFD；
  - `formula`：公式问题，即引擎的 `math_problems`；
  - `structure`：小问分值与总分是否一致。
  - `question` 取三层中最差的一个。
  - 字形没问题不代表整题没问题，公式能解析也不代表忠实于原页。
- Dev 上（base106）2,423/9,439 道题（25.7%）带已知缺陷或证据不足信号。
- 给 NEXUS 的建议（不代替 NEXUS 决定）：`question == known_defect` 的记录不进入可检索集合。CONVERGENCE C1 发现 226 个损坏的 `source_id` 仍可检索，正是这一类。

## 4. 生命周期（提案，需三方协调）

- 每次 TITAN 运行都是一个**不可变版本**：`run_id`、`served_commit`、输入清单 SHA。下游钉的是版本，不是"最新"。
- 新运行发布时，TITAN 提供一份**差异清单**，按 `record_id` 逐条列出：
  - `unchanged`；
  - `text_changed`，附新旧文字的哈希；
  - `evidence_changed`；
  - `removed`；
  - `added`。
- 下游据此只重新评估受影响的记录，不用整体重跑；旧版本保留，可以复现。
- 撤回：TITAN 发布 `revoked` 清单（`record_id` + 原因 + 证据）。下游对依赖这些记录的知识、检索条目和生成产物做失效处理，不能静默覆盖。
- ATHENA 迁移：ATHENA 已能拒绝未知版本，并已把钉从 `8728113` 迁到 `b1e98fe`。下一次迁移可以直接用差异清单核对受影响的题。
- 差异清单工具可以从 `tools/corpus/a1_compare.py` 的逐题比较扩展而来，但**尚未实现**。
