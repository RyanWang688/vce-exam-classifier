# glyph-evidence/v2 接口规格（提案）

写于 2026-12-13（AEGIS TRANSCENDENCE）。

> **状态**：TITAN 一侧已实现生产端（离线旁路文件和引擎证据记录），并在 TITAN 自己的 Dev 实验 W1 中使用。
> **这不是三引擎联合测试**：NEXUS、ATHENA 没有读过它，它们的代码也没有改动。字段需要两方确认后才算生效。
> 文档不含任何试卷原文。

## 1. 为什么从 v1 升级

v1 提案（AEGIS 报告检查点 8 §7）只有"接受 / 弃权"。下游无法区分下面这些情况：

- "字符已证实但公式结构没人看过"；
- "证据冲突"；
- "证据被撤销"。

v2 把**证实到哪一层**写成显式状态，并规定状态只能沿证据往上升，不能被推断出来。

## 2. 状态（每条记录恰好一个 `status`）

| status | 含义 | 必须同时具备的证据 | 下游可以怎么用 |
|---|---|---|---|
| `page_visual_confirmed` | 文字层这一处画出来的墨迹，和某个标准字形画像在原页上对得上（WITNESS-V，216 dpi，距离 ≤ 0.30） | `drawing_key`、`render.dist`、`render.page` | 证明"这里确实有墨迹、形状是这个"，**不证明是哪个字** |
| `char_identity_confirmed` | 在上一层基础上，字符身份被接受 | 上一层的全部证据，加上：规则 L（≥2 个其他家族证人，且无反证）；规则 X 不冲突；单字符 | 可以替换文字层的这个字符。**不代表公式或题目正确** |
| `structure_confirmed` | 这个字符所在的公式结构（分式、上下标、根号、矩阵）已与原页比对一致 | `structure.method`、`structure.judge`、`structure.ref` | 可以信任这一处的结构 |
| `question_confirmed` | 整道题对照原页判定为完全正确 | `question.judge`、`question.protocol`、`question.date` | 可以作为这道题的已验证输出；仍不等于独立人工评价，除非 `judge` 是独立评价人 |
| `conflict` | 证据互相矛盾：证人之间不一致；规则 X 自相矛盾；同一字体 + 编码在同一页对应到两个不同的字 | `conflict.kind` 加双方的值 | 不得替换。要报警，交给人工 |
| `insufficient_evidence` | 原页对得上，但证人不足（少于 2 个家族，或只有本家族） | `witness.families` | 不得替换，保持原样，并标记为风险 |
| `revoked` | 曾经被接受，但它依赖的证人库版本或画像被撤销 | `revoked.by`（库哈希或原因）、`revoked.at` | 立即作废，回退到旧值 |
| `not_verified` | 这一处没有进入任何验证流程 | — | 默认值。**不能把它当作"通过"** |

**升级规则**：

- 状态只能按 `page_visual_confirmed → char_identity_confirmed → structure_confirmed → question_confirmed` 逐级上升，每一级都要有自己的证据。
- 任何一级出现矛盾，状态都变为 `conflict`。
- 证人库或画像版本被撤销，所有依赖它的记录都变为 `revoked`。

## 3. 记录格式

```json
{
  "schema": "glyph-evidence/v2",
  "paper_sha256": "…",
  "page": 3,
  "origin": [x, y],
  "coord": "pdf-user-space-y-up",
  "drawing_key": {"font_object": "<fontname>#<objid>", "cid": 17},
  "text_claim": {"value_class": "private_use|replacement|control|empty|ok", "lies": false},
  "render": {"dist": 0.12, "dpi": 216},
  "witness": {"value": "<单字符>", "families": 3, "library": "witness-lib@<sha256>", "rule": "L-loo+X"},
  "status": "char_identity_confirmed",
  "conflict": null,
  "revoked": null,
  "producer": {"engine": "TITAN", "version": "witness-sidecar/v1", "commit": "8728113"}
}
```

- `witness.value` 是字形身份（单个字符），不是题目文字。
- 但坐标加字符可以拼出原文片段，所以**按卷的记录文件和题目文字同等对待**：只放本机，不进仓库，不发给外部服务。
- 能公开交换的只有**聚合统计**和**字段规格**。

## 4. 给 NEXUS、ATHENA 的风险记录（不含原文）

只给聚合的、文件名级别的信息：

- **文字层撒谎的卷清单**：有空白文字覆盖墨迹、偏移编码、旧式编码的卷，只列文件名和类型（见 AEGIS 报告检查点 8、10）。凡是直接读文字层的引擎，都应把这些卷视为高风险。
- **同名不同字体对象**：225/523 份 Dev PDF 里有同名但不同的字体对象，按"字体名 + 编码"建立的任何映射在这些卷上都不可靠（检查点 10）。
- **原理上不可区分的字对**：`I/l`、连字符/减号、数学斜体/普通字母。这些字只靠形状**不能**升到 `char_identity_confirmed`，需要上下文或结构证据。
- **W1 的端到端结论**：见 AEGIS 报告检查点 13。字形证实带来的整题收益很小。下游不应因为"字符已证实"就提高对整题的置信度。

## 5. 版本与撤销

- 证人库每个版本记录 SHA-256，旁路文件里写着 `version`。
- 撤销：发布撤销清单 `{library_sha, reason, date}`。消费方按 `witness.library` 找出受影响的记录，把它们改为 `revoked`。
- TITAN 引擎在旁路文件缺失或版本不符时，不使用证人（失败即关闭）。

## 6. 需要另外两个引擎确认的事项（BLOCKED，等待对方）

1. 坐标约定：PDF 用户空间 y 向上，还是页面比例。
2. 是否需要 `structure_confirmed` 这一级，还是由各自的结构验证器负责。
3. 撤销清单的投递方式（文件或接口）。
