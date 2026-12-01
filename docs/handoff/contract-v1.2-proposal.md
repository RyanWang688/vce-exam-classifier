# Contract v1.2 提案：公式身份、候选与定位（待 Gemini MIE 确认，未实现）

状态：**提案**。在 Gemini 侧确认接口之前不改 `export_contract.py` 的输出，不改 v1.1 已有字段的含义。v1.2 只增加可选字段，v1.1 的消费者可以忽略它们。

## 1. 为什么要改公式 ID

v1.1 的 `formula_id` 是位置编号（`<record_id>#f<n>`）。第 48 轮实测：同一代码三次运行完全稳定（9970 个公式），但只要某次代码改动让一道题前面多出或少掉一个公式，后面所有公式的 ID 都会移位，历史审查结论、人工裁定、Gemini 侧的 MathIR 证据就会挂到错的公式上。公式内容被修正（例如积分上限修好）时，如果 ID 依赖内容，又会让“修正前后是同一处公式”的关联断开。所以把三件事拆开：

| 字段 | 含义 | 什么时候变 |
|---|---|---|
| `source_anchor` | 公式在原文档里的位置身份：`<document sha256 前 16 位>:p<页码>:<区域指纹>`；区域指纹 = 页面坐标量化到 1/200 页后的框 + 框内原生字形（或扫描件的墨迹）的哈希。Word 用 `<document>:<段落 / OMML 路径>` | 只有原文档或页面渲染方式变了才变；提取算法修改不影响 |
| `content_fingerprint` | 提取出的数学内容的指纹：规范化 token 序列（与计分器同一规则，写明计分器版本）的哈希 | 内容一修正就变——这正是要的：能看出“同一处公式，内容变了” |
| `extraction` | `{parser_commit, route, scorer_version}`：哪一版代码、哪条路线（原生 / 视觉 / 混合）产生的 | 每次重新提取都可能变 |
| `occurrence_id` | `source_anchor` + 同一锚点内的序号（极少数一个框里两个公式时） | 同 `source_anchor` |

- 历史证据（审查、裁定、MathIR 证明）挂在 `occurrence_id` 上，同时记下当时的 `content_fingerprint` 和 `extraction`：以后内容修正，关联不断，但能明确看出证据针对的是旧内容，需要重新确认。
- v1.1 的 `formula_id` 保留（向后兼容），v1.2 另加 `occurrence_id`。

## 2. 候选与冲突（混合识别的证据）

```
"candidates": [
  {"route": "native|visual|omml", "latex": "...", "raw": "...", "producer": {"parser_commit": "...", "model": "pix2text-mfr-1.5@1cef9f0"},
   "verification": {"glyph_inventory": "match|mismatch|unavailable", "script_sizes": "match|mismatch|unavailable",
                    "missing": {...}, "extra": {...}}}
],
"selected": {"route": "...", "reason": "glyph_verified|only_candidate|none"},
"uncertainty": "verified|conflict|visual_only|unverified"
```

- 冲突时**不选**：`selected.reason = "none"`，所有候选原样保留。
- 语法合法、可计算、两条路线一致都**不是**核实；只有原生证据核对通过才是 `verified`，且只说明“符号清单和上下标字号一致”，不说明作用范围正确（第 48 轮已证实这一盲区）。

## 3. 定位

```
"localisation": {"page": n, "box": [x0, y0, x1, y1], "units": "page_fraction", "method": "native_glyphs|detector:<name>@<rev>|oracle",
                 "complete": true|false|null}
```

- 定位器是可替换接口；MFD 1.5 因许可证冲突（模型卡 MIT vs 权重元数据 AGPL-3.0）只用于评测，不会出现在正式数据的 `method` 里，直到许可证确认。

## 4. 需要 Gemini 侧确认的问题

1. MathIR / 证明结果挂在 `occurrence_id` 上是否可行；是否需要我们在内容修正时主动发“内容变更”事件。
2. `content_fingerprint` 的规范化规则：用我们的计分器规则（带版本号），还是由 MathIR 侧给出语义层的指纹（两者可以并存）。
3. 候选冲突时，Admission Policy 是否一律拒收，还是允许人工复核后放行。
4. A–G 错误归因里，“定位错误”（框不完整、两个公式并框）归到哪一类。

只共享 dev 诊断数据；不改 Gemini 工作树；不提前合并两个引擎。
