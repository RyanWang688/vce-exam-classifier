# OPERATION CONVERGENCE · TITAN 架构审查（§14，第一次联合架构审查）

写于 2026-12-13，在 TITAN 自己的工作区（main）完成。生产状态 HOLD。

> **范围说明**
>
> - 下面的接口判断都来自真实 Git 文件和真实运行。对另外两个引擎，只把代码用 `git archive <sha>` 导出到临时目录后读取或调用，**没有改动、没有检出、没有合并**它们的分支或工作树。
> - 这是 TITAN 单方面的审查，**不是三引擎联调**。结论里涉及 NEXUS、ATHENA 内部行为的部分，需要两方各自确认。
> - 复现工具：`tools/convergence/probe_consumers.py`，输出只有聚合统计，不含试卷原文。

## 1. 基准核对

| 引擎 | 分支 | 指令基准 | 实际远端（2026-12-13 核对） | 与 main 的关系 |
|---|---|---|---|---|
| TITAN | main | `8728113` | `6eb8b5b`（本轮检查点 13，在基准之后） | — |
| NEXUS | feature/mathematical-intelligence-engine | `44367ad` | `44367ad`，一致 | 落后 main 168 个提交，领先 9 个 |
| ATHENA | feature/pedagogical-intelligence-engine | `f62cdbc` | `f62cdbc`，一致 | 落后 main 100 个提交，领先 64 个 |
| 集成分支 | integration/project-singularity | — | **不存在** | — |

- NEXUS 的本地工作树有未提交的改动，属于 NEXUS，本审查没有碰。
- **中央语料**：`vce-corpus.cmd TITAN status` 返回 `cc1-d7190edc0269-40731c7fc171`，角色 TITAN，可用 487 份，退出码 0。
- CC1 编号里的 `d7190edc0269` 正好是本轮核对过的 `Exam Training.zip` 的 SHA-256 前缀。这个压缩包的 1,424 份文件与已登记语料逐份一致，没有新材料（见 AEGIS 检查点 13）。
- `verified_bytes` 返回 null：**网关没有证明字节可读**。TITAN 本轮对 Dev 文件的读取是逐份核对 SHA 的（运行完整性 ok），但这是 TITAN 自己的核对，不是网关的。

## 2. TITAN 的核心职责（实际在做的）

- 原始文档 → 题目记录：
  - 切题、小问；
  - 文字层与字形恢复；
  - 公式结构；
  - 图和表的裁图；
  - 分值。
- 产物是每份卷一个 `<sha12>.bank.json`（`vce-question-bank`，`schema_version` 2）加 `_run.json`（提交号、Split 哈希、输入完整性）。
- 原始证据研究：
  - SRCA 文字守恒；
  - OBJKEY 字体对象身份；
  - WITNESS-V 原页证实；
  - 规则 X 自相矛盾弃权。
- 这些目前只是离线证据，**没有进入引擎输出**：W1 实验失败，开关保持关闭。

## 3. 正式接口：实际提供 / 实际消费 / 只是提案

| 接口 | 生产方 | 实际消费方（有代码证据） | 状态 | 实测 |
|---|---|---|---|---|
| `vce-question-bank` v2（按卷 `bank.json`） | TITAN `index.html` | NEXUS `mie.data.claude_contract.ingest_claude_bank_export`；ATHENA `vce_pie.oracle.corpus.DevCorpus/Atlas106.open_paper` | **正式、在用** | 两方都实测通过，见第 4 节 |
| `_run.json` 运行来源 | TITAN `headless-run.mjs` | ATHENA（钉住 `served_commit` 和文件 SHA-256） | 在用 | ATHENA 接受 base106，拒绝其他运行（正确地失败即关闭） |
| `question-record/v1`（`contracts/question-record.v1.schema.json`） | 仓库里有模式文件 | NEXUS 能识别（`_is_contract_v1_record`） | **TITAN 引擎没有输出它**：`index.html` 只导出 `vce-question-bank` | 未运行 |
| `evidence-slice/v1` | 仓库里有模式文件 | 没有找到消费方代码 | 提案或闲置 | 未运行 |
| Formula Contract v1.2 | `docs/handoff/contract-v1.2-proposal.md` | NEXUS 有 v1.2 生命周期重放（`apply_contract_v12_events`） | **TITAN 没有实现**：`glyph_evidence` 一律是 `unavailable` | 未联调 |
| `glyph-evidence/v1`、`v2` | v2 在本轮提出 | 无 | **只是提案** | 只在 TITAN 内部 W1 用过 |
| NEXUS `mie` 包（进程内导入） | NEXUS | ATHENA 有 6 处 `from mie…` | 依赖**没有钉版本** | ATHENA 实际导入哪个 `mie`：**未测**（ATHENA 工作树里没有找到虚拟环境） |
| ATHENA → NEXUS 远程求解 | — | ATHENA `prometheus/nexus.py` 自己写明 "Remote NEXUS service remains blocked" | BLOCKED | 正式独立验证 0/10，与指令一致 |

## 4. 实测的兼容性证据

**NEXUS 消费 TITAN 输出**：

- 输入：W1 的 123 份 Dev 卷，2,114 道题，base106 输出；
- 调用的代码：NEXUS `44367ad` 的导出副本，用 NEXUS 自己的虚拟环境。

| 结果 | 数值 |
|---|---|
| 接收 | 2,114/2,114，警告 0，约 27 秒 |
| 识别的契约 | `vce-question-bank/v2` |
| `verification_status` | 全部 `unverifiable` |
| `quarantined` | 2,114（全部隔离） |
| `retrievable` | **2,104** |
| 可用于 RAG、可用于命题 | 0、0 |
| `papers_imported` | 0（按卷的 `paper` 元数据没有被读进去） |

**发现 C1（风险，交 NEXUS 处理）**：TITAN 输出里有 226 道题含 U+FFFD，也就是 TITAN 自己知道已损坏的题。

- 这些题在 NEXUS 里**全部是 `retrievable: true`**；
- 其中 19 道是 `pending_human_review`，没有降为 `dev_diagnostic`；
- 也就是说，TITAN 知道坏了的内容可以被 NEXUS 检索到。

**发现 C2（接口缺口，双方）**：TITAN 的字形和来源证据（`paper.meta.glyph_evidence`、SRCA 的风险标记）**没有任何通道传到 NEXUS**。

- W1 候选的输出和 base106 输入 NEXUS 后，统计完全相同；
- 所以 TITAN 在证据上的改进或撤回，NEXUS 都看不见。

**发现 C3（疑似非确定性，交 NEXUS 确认）**：同一份 base106 输入，两次调用的 `structural_links_count` 分别是 985 和 981，其他计数相同。

- 只观察到两次，**没有定位原因**。

**发现 C4（TITAN 自身的身份缺陷，TITAN 负责）**：`source_id` 不唯一。

- base106 的 Dev 输出共 9,439 道题，只有 8,948 个不同的 `source_id`，有 491 条记录与别的记录同号；
- 其中 113 条重复发生在同一份卷内（32 份卷），其余是跨卷重复；
- 原因：`source_id` 由出版方、年份、文件名标签、题号拼成，**不含文档哈希和出现序号**；
- 后果：下游按 `source_id` 去重或建立关联时，可能把不同的题合并成一道。这正是指令 §06 禁止的情况。

**ATHENA 消费 TITAN 输出**：调用 `Atlas106`，代码是 `f62cdbc` 的导出副本。

- base106：接受，白名单 36 份，36 份全部打开成功（与 ATHENA 的 36 份语料权限一致）。
- W1 候选运行：**拒绝**，因为提交号和 `_run.json` 哈希都不符。

**发现 C5（失效机制缺失）**：

- ATHENA 的钉版很严格，这是好事；
- 但 TITAN 的任何修正或撤回，**只能靠 ATHENA 改代码换钉**才能传过去。没有撤回通知，也没有依赖失效机制；
- NEXUS 一侧也没有找到按 TITAN 运行版本让旧记录失效的代码；
- 指令 §06 要求的"错误历史知识同步失效"，目前**三方都没有实现**。

## 5. 功能重叠

| 重叠 | 位置 | 性质 | 建议 |
|---|---|---|---|
| 公式解析成结构 | TITAN 生成 LaTeX；NEXUS `parse_to_canonical_ir` 再解析一遍 | 必要的分工：TITAN 负责忠实于原页，NEXUS 负责语义 | 保留。TITAN 不建通用语义 IR |
| 损坏检测 | TITAN 的 U+FFFD、SRCA 标记；NEXUS `has_damaged_latex_syntax` | **可以消除一部分**：NEXUS 只能看到 LaTeX 语法是否损坏，看不到"语法正确但字错了" | TITAN 按题输出风险状态（第 6 节），NEXUS 消费，不必猜 |
| 题目身份和去重 | TITAN 的 `source_id`；NEXUS 的 `QuestionDeduplicator` | 必要（NEXUS 要做语义去重），但它依赖 TITAN 身份正确，而 C4 说明目前不正确 | TITAN 先修身份 |
| 求解器 | ATHENA `math_gateway.solve`、`prometheus`；NEXUS 的求解器 | ATHENA 自己注明是本地复算，NEXUS 远程是 BLOCKED | 不属于 TITAN，记录在这里 |
| TITAN 的数学结构辅助 | TITAN 的 ATLAS L0–L3 和结构检查 | 用于忠实度验证（版面是否和原页一致），不做求解 | 保持在"感知"边界内 |

## 6. TITAN 建议的衔接方案（提案，需要协调者和两方确认）

1. **先修 TITAN 自己的身份**（C4）。新增稳定的出现身份：
   - `occurrence_id = sha256(paper_sha256 + section + number + occurrence)`；
   - 旧 `source_id` 保留为别名，保持兼容。
   - 需要单独预登记、回归检查和全量对比，因为这会改变输出。
2. **按题的证据状态**：
   - 每道题输出 `evidence.status`，取值用 `glyph-evidence/v2` 的 8 个状态的题目级汇总；
   - `not_verified` 是默认值，永远不能当作通过；
   - 再加上风险标记：含 U+FFFD、SRCA 标记、文字层撒谎的卷。
   - 这一项给 NEXUS 一个**不用猜**的理由去降低可检索性（C1、C2）。
3. **撤回清单**：
   - TITAN 每次运行发布 `{run_commit, run_json_sha256, supersedes, revoked_occurrences[]}`；
   - 消费方按运行版本让旧记录失效（C5）；
   - ATHENA 现有的钉版机制可以直接作为"接受哪个版本"的开关。
4. **集成分支**：
   - 建议由协调者建立 `integration/project-singularity`，用钉住的 SHA 加适配器引用三方，**不合并核心分支**；
   - 第一项联合门禁就用本审查的探针：TITAN 产物 → NEXUS 接收 → ATHENA 打开；
   - 每次 TITAN 发布新运行都要跑一遍，检查 C1 到 C5 的指标。
5. **出版闭环**（§07）：TITAN 可以读取 ATHENA 的最终学生卷 PDF，做"学生实际看到的符号"核验。
   - 这需要 ATHENA 提供成品 PDF 和对应的语义记录；
   - 目前没有这样的产物，所以**未运行**。

## 7. 还没有运行的联合流程

- 原始卷 → TITAN → NEXUS 语义 → ATHENA 命题 → 出版 → TITAN 重读 → NEXUS 独立求解：**整条链从来没有跑通过**。
- 本审查只跑通了第一段：TITAN 产物分别被 NEXUS 和 ATHENA 接收。
- 正式独立整题求解：0/10。
- 撤回传播：0，因为机制不存在。

## 8. 交给责任方的任务（正式任务记录，本审查不改动对方代码）

| 编号 | 责任方 | 内容 |
|---|---|---|
| T-C1 | NEXUS | TITAN 文字含 U+FFFD 的题仍然可检索，请评估是否改为不可检索 |
| T-C3 | NEXUS | 同一输入两次接收，`structural_links_count` 是 985 和 981，请确认是否非确定 |
| T-C4 | TITAN | **已完成（2026-12-13，`b1e98fe`）**。卷内重复 113 → 0；新增 `record_id`，规则同 `export_contract.py`，所以没有另起 `occurrence_id` 这个名字。跨文件的同号仍共用 `source_id`，需要按文件区分的消费方改用 `record_id`（接口变化，待 NEXUS 确认）。见 AEGIS 检查点 14 |
| T-C2/C5 | TITAN 牵头，三方 | 证据状态和撤回清单的字段与投递方式（见第 6 节第 2、3 项） |
| T-A1 | ATHENA | 进程内导入的 `mie` 没有钉版本，请确认实际版本和来源 |
