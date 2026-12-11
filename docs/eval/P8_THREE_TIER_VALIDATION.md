# P8 三级验证体系

不再为每一项小规则改动重跑 635 份全量。候选版本按顺序过三级，前一级不通过不进下一级。门禁记录在 `docs/eval/gates/<commit>.json`，只有计数、文件名和判定，没有试卷原文。

## 第一级：局部最小复现和模块测试

- 内容：`tests/regression.js`（加 paper-check、bank-check），从候选版本的冻结检出无头运行；工具层的单元测试（`tests/test_tier_gate.py` 等）。
- 命令：
  ```
  node tools/corpus/headless-run.mjs --regression --root <冻结检出> --workers 3
  python -I -X utf8 tools/corpus/tier_gate.py tier1 --commit <c> --log <回归日志>
  ```
- 通过条件：已运行用例全部通过，paper-check、bank-check 0 失败，并且**缺失文件只能是登记过的 4 项**（mocksac.pdf、AURORA1.pdf、AURORA2.pdf、mocksac.docx）。多出任何缺失都判 BLOCKED：那说明冻结检出没接好测试文件，不是“少跑几条也算过”。
- 每次修规则先在这一级写最小复现用例（原文件复现，写进 `tests/regression.js`）。

## 第二级：分层风险抽样

- 样本：`tools/corpus/tier2-sample-v1.json`，由 `tools/corpus/tier2_strata.py` 生成，**预先登记、冻结**；要换样本就加 v2，不改 v1。
  - 只用 dev。val / holdout / blind 不描述、不抽样。
  - 排除 61 题所在的 13 份卷（第一级已有用例钉住，第二级要看别处）。
  - 每份卷有五个维度：出版商、年代、数学字体（取文字层字体资源：Times 斜体、Cambria Math、Symbol / MT Extra、LaTeX CM、无数学斜体、无文字层、Word）、解析路线（矢量 / OCR / Word）、数学结构（分数、积分、根号、求和 / 极限、矩阵 / 数组、分段、向量、嵌套上下标，按参考快照的题目文字计数）。
  - 贪心覆盖：每个层至少 N 份（出版商按规模，每 12 份 1 份、至少 2 份；年代 10；字体 4；路线 8；数学结构 8；年代×字体每格 1），同一出版商同一年最多 2 份；平局按种子哈希，不看对错。
  - v1：69 份卷、1218 题，覆盖 23 家出版商、4 个年代、8 类字体、3 条路线、8 类数学结构、20 个年代×字体格。未满足的两层（LaTeX CM 只有 3 份、年代未知 10 份）是被“同出版商同年最多 2 份”挡住的，照实记在文件里。
- 命令：
  ```
  node tools/corpus/headless-run.mjs --root <冻结检出> --version <c> --out <仓库外目录> \
       --split tools/corpus/tier2-sample-v1.json --set dev --workers 3 --no-resume --no-housekeeping \
       --ocr-cache <共享 OCR 缓存> --assets <共享资产库>
  python -I -X utf8 tools/corpus/tier_gate.py tier2 --commit <c> --run <输出目录> --ref <参考全量快照> [--review <判定文件>]
  ```
- 比较：逐题全文对参考全量快照（同一批卷），沿用 `whole_question_diff.py` 的分级（severe / loss / structure / symbol，加题目增减）。题号、分值、报错按卷核对。
- 页面核对按风险分层，不是“全看或不看”：
  - 高风险（severe、loss、题目增减）：**每一条**都要有原页判定；
  - 低风险（只有 symbol / structure）：按种子随机抽 30 条（不足 30 全看）。
  - 判定值：improved / neutral / both_wrong / regressed。判定来自看原页，工具不判对错。
- 状态：
  - PASS：运行完整性 ok、0 报错、要求的判定齐全、0 regressed；
  - BLOCKED：完整性或报错问题、任何 regressed、缺高风险判定；
  - REVIEW_PENDING：只缺低风险抽样判定。

## 第三级：重要候选的冻结全量 + 原页差分

- 只有第一、二级都 PASS 的提交才能进。`headless-run.mjs` 对“含 val 或 300 份以上、从冻结检出运行”的任务强制检查：`--gate docs/eval/gates/<c>.json` 必须显示 tier1、tier2 都是 PASS，否则拒绝启动；`--no-gate "<理由>"` 可以越过，理由写进 `_run.json`。
- 全量要做输入哈希核对（不加 `--skip-input-check`），val 只计数。
- 差分和页面核对规则同第二级（`tier_gate.py tier3`）。

## 共享缓存

两类缓存都在仓库外：

| 缓存 | 键 | 完整性 | 可重建性 |
|---|---|---|---|
| `_assets`（裁图、配图） | 内容 SHA-256 即文件名 | 全部重算哈希；清单里每一行都要能找到文件 | 键就是内容，重算哈希即可 |
| `ocr-cache`（OCR 结果） | 页面算的哈希链（图像像素 + 之前的图 + 阶段 + 引擎版本） | 文件名格式、所在子目录、JSON 可解析、形状正确 | 同一冻结代码、同一批卷，对空缓存冷跑一遍，新条目必须与共享缓存逐字节相同，题目输出必须与热缓存运行相同 |

- `tools/corpus/cache_verify.py integrity | rebuild`，只读，不删、不改、不移动任何缓存文件。
- P8 起 OCR 缓存的写入：只收形状正确的条目，先写临时文件再改名（不会留下写了一半的条目），已有条目不覆盖；遇到同键内容不同会计数（`_run.json` 的 `ocr_cache.existing_differs`），作为可重建性的持续证据。

## 资源和额度

- 第一、二级默认 3 个 worker；三级运行不并行（第一级跑完再跑第二级）。
- 全量运行加 `--no-housekeeping`（删除冻结期间清理本来也只是 dry-run，这里直接不调用）。
- 付费 API 0。没有任何一级调用外部模型。
