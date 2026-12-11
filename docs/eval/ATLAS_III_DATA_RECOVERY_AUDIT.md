# ATLAS III P0/P1：研发证据恢复与资产完整性审计

日期：2026-12-10。代码起点 `492e4d5`（index.html），远端 HEAD `1115c98`，开始时本地与远端一致。

## 1. 事故

- 时间：2026-12-09 约 18:54Z（墨尔本 12-10 05:54）。
- 起因：另一个会话为释放磁盘空间，按“文件夹名不在保留名单 `base100–103` 里就删”的规则，删除了 `D:\workshop\vce-bank` 下 117 个文件夹。删除方式是 `robocopy /MIR` 空目录加 `rd /s /q`，没有经过回收站。
- `nested`（测试输入）和 `titan`（冻结审计、账本、根因、冻结清单）都在这 117 个里。base48–99、dev7、r45、run1、run2、test-build 一起被删，只剩各自的 `.log`。
- 本会话写的 `snapshot_housekeeping.py` 在事故时还不存在，之后也只做过 dry-run。
- 根因：删除依据是目录名，而目录名不说明一个目录是不是证据。

## 2. 立即措施（P0）

- 建立删除冻结标记 `D:\workshop\vce-bank\.deletion-frozen`。存在时 `prune --apply` 降级为 dry-run，快照和共享图片都不删。有测试覆盖。
- 本轮所有调查都是只读的。唯一的写入是把已核验的测试 PDF 放回原路径，以及把恢复副本放进新目录。

## 3. 只读调查范围

| 位置 | 结果 |
|---|---|
| 回收站（C:、D:，本用户） | D: 只有 12 个不相关旧文件，没有 vce-bank 的条目 |
| 卷影副本 | 查询失败，没有可用副本 |
| Windows 文件历史 | 未启用 |
| OneDrive 两个目录 | 没有相关文件 |
| 其他工作树（30 个 vce-frozen-*、vce-old、vce-titan-sandbox） | 只有语料 junction，没有 titan 数据。没有修改 |
| 按文件名搜索 D:\ 和用户目录 | 找到语料 zip 和本会话临时目录里的副本 |
| 会话记录（Claude Code jsonl、Codex） | 找到删除命令本身，以及写 titan 文件的全部命令 |
| 本会话临时目录 | 找到账本 base69 原件副本、61 题审计导出 |

**磁盘级恢复没有做。** C: 和 D: 在同一块 Samsung PM9A1 NVMe SSD 上。SSD 开了 TRIM，删除后的块大概率已被清零。恢复工具会在同一块盘上读写，可能覆盖残留数据。要做必须先得到用户授权，本轮不建议做。

**原始哈希：** `titan/p0/freeze-base85.json` 记录了 66 个 titan 文件各自的 SHA-256。这个清单本身也被删了，单文件哈希当时也没有打印出来。所以除了 nested PDF，没有任何资产能和原始哈希比对。只有 base85 的聚合哈希前缀（`7a3865c7743ac04e…`）和文件数（1248 个 JSON、66 个文件）还留在报告里，而 base85 本身已经不在了。

## 4. 逐项恢复状态

| 资产 | 状态 | 依据 |
|---|---|---|
| `nested/…/2008 MAV Trial Exam 1.pdf` | **VERIFIED RECOVERED** | 从语料 `2008/MAV/2008 MAV Trial Exams.zip` 取出，SHA-256 `baab1d89…fcfab1b3` 与 split v4 记录一致，放回原路径。语料里同名的散装 PDF 哈希是 `9ffb8e18…`，等于 zip 里的 **Exam 2**，没有使用 |
| `ledger196-base69.json` | UNVERIFIABLE（来源可证） | 临时目录的 `ledger196.json` 就是 12-06 18:54Z `cp` 到 titan 的那份，之后未改动（mtime 18:38Z）。没有原始哈希 |
| `ledger196-base72 … base85.json` | **RECONSTRUCTED** | 按会话记录重放 6 条转换命令。依赖已删除快照的文本比较，用当时打印的输出代替。各步判定计数与记录完全一致：base74 109/70/13/4，base77 114/66/13/3，base79 119/57/13/7，base85 120/56/13/7。字节是否一致未知 |
| 61 题判定 `verdicts.json`（base85） | PARTIAL RECOVERY | 61 个 id 的判定和备注都保留在 `audit-base95/99/102-items.json` 里，这些文件是删除前由 `audit95.py` 从原文件导出的。原文件的字节格式未知 |
| `verdicts-base95.json`、`verdicts-base99.json` | RECONSTRUCTED | 用记录的脚本在保留下来的审计导出上重放。base95 的状态转移计数与记录一致；base99 是 W 41 / C 20，与报告一致 |
| 61 题清单 `items.json` | PARTIAL RECOVERY | id、试卷、节、题号、序号、页码、base85 全文都在。丢失：base66 文本和裁剪区域 |
| 61 张原页截图 `q00–q60.png` | 11 张 UNVERIFIABLE，50 张 MISSING | q09 q10 q22 q35 q38 q39 q40 q49 q51 q52 q53 是会话记录里 Read 调用带的图片，可能被重新编码过。其余可以从 PDF 重新渲染，但那是新产物，不能当冻结截图用 |
| `causes.json`、`p0/open-causes.json` | 可按需重建 | 家族分组以字面量写在 `ocause.py` 里，报告 §4 也有表。本轮没有生成文件 |
| `p0/freeze-base85.json` | MISSING | 见上 |
| base85 冻结快照（1248 个 JSON） | MISSING | 历史结果保留在报告里，无法重新测量 |
| base48–99 等 113 个快照 | MISSING | 只剩 `.log` |
| `titan/reg-*.log` | MISSING | 通过数已写在各节报告里 |

所有恢复出来的副本都放在 `D:\workshop\vce-evidence\titan-recovered-2026-12-10\`，每项状态写在 `RECOVERY_STATUS.json` 里，重放脚本放在 `scripts/`。**没有写回 `vce-bank\titan`**，避免把重建数据当成原冻结基准。

## 5. 2008 MAV Trial Exam 1 重新测量

- 输入：上面核验过的 `baab1d89…`。代码：`1115c98`，index.html 与 `492e4d5` 相同。快照：`vce-bank\remeasure-nested-1115c98`，登记为复核证据。
- Q12（账本 #310、#311）的文字与 `base103` 完全相同：
  - #310 `y=\int \sqrt{x^{4}+1}dx` 仍然正确，**已修好，本轮实测确认**；
  - #311 `[f(t)]^{3}` 下限 1 仍然丢失，**未修好**。
- 账本合计：已修好 123，现在 123 项全部是本轮实测。
- 这份卷有 6 题与 `base103` 不同（Section 1 Q2、Q5，Section 2 Q1、Q3、Q4、Q5）。全部是指数归回宿主，属于 `base104` 修的那一类：
  - 例如 `\frac{(y-k)^{2}}{b^{2}}-\frac{(x-h)^{2}}{a^{2}}=1`、`y=80-e^{-80kt+\ln 79}`、`\sqrt{1-(2x+1)^{2}}`；
  - Section 1 Q2 已对照原页第 1 页，与原页一致；其余 5 题按结构判断，没有逐页核对；
  - 从对变错 0。
- 顺带发现：这个文件的内容其实是“2008 Trial written examination 2 – Multiple Choice Solutions”（第 1 页标题），文件名和内容对不上。分母和身份按 split 记录的哈希不变。

## 6. 资产治理（P1）

`tools/research_assets.py`：

- **登记表** `D:\workshop\vce-research-vault\register.json`，同时生成 `vce-bank\.assets.json` 给清理脚本读。

| 类别 | 保护 | 备份 |
|---|---|---|
| raw_corpus 原始语料 | 不删 | 只记 split 里的 SHA-256，不复制 |
| sealed_corpus 封存集 | 不读 | 只记 split 里的 SHA-256 |
| frozen_baseline 冻结基准 | 不删 | 金库 |
| review_evidence 人工复核证据 | 不删 | 金库 |
| research_ledger 研发账本 | 不删 | 金库 |
| recovered_evidence 恢复证据 | 不删 | 金库 |
| regenerable_cache 可再生缓存 | 经授权才删 | 无 |
| temp_output 临时输出 | 经授权才删 | 无 |
| git_worktree 工作树 | 只由所有者管理 | 无 |
| shared_images 共享图片 | 孤立文件只报告 | 完整性检查 |

- **清理默认拒绝**：`snapshot_housekeeping.py prune` 只考虑登记为 `temp_output` 或 `regenerable_cache` 的快照。没登记的一律保留，并报告原因“unregistered”。`_assets` 孤立图片要在登记里显式写 `orphan_delete: true` 才会删，当前是 `false`。
- **金库**：`D:\workshop\vce-research-vault\objects\<sha 前 2 位>\<sha256>`，按内容寻址。镜像在 `%USERPROFILE%\vce-research-vault-mirror`。
  - 注意：C: 和 D: 是同一块物理盘。镜像能防误删目录，防不了整盘故障。要做到真正分离，需要用户提供外部或其他位置。本轮没有上传任何东西到云端。
- **当前登记**：

| 资产 | 类别 |
|---|---|
| base103、base104 | frozen_baseline |
| base100–102 | temp_output |
| `_assets` | shared_images |
| ocr-cache | regenerable_cache |
| nested、语料 | raw_corpus |
| split v4 | sealed_corpus |
| 报告目录 | research_ledger |
| 恢复证据、本会话临时目录副本、nested 重测快照 | evidence |

- **核验结果**（`verify`）：
  - 3230 个对象，金库和镜像都是 0 损坏；
  - 还原演练：最新清单 3300 / 3300 个文件还原后 SHA-256 一致；
  - 冻结文件被改 0，原路径缺失 0；
  - `_assets` 15664 个文件，文件名与内容哈希不符 0，被引用但缺失 0，孤立 0。

## 7. 仍需用户决定

1. 是否授权磁盘级恢复。不建议：SSD + TRIM，成功率很低，还会在同一块盘上大量读写。
2. 是否提供与本机分离的备份位置（外接盘或私有存储），让金库镜像真正离开这块盘。
3. 删除冻结（`.deletion-frozen`）何时解除。解除前，任何清理都只是 dry-run。

## 8. P8：共享缓存完整性与可重建性（2026-12-12）

工具 `tools/corpus/cache_verify.py`，只读：不删、不改、不移动任何缓存文件。

| 检查 | 运行前 | base105 全量后 |
|---|---|---|
| `_assets` 文件 / 哈希一致 | 15664 / 15664 | 15784 / 15784 |
| 资产清单行 / 目标存在 | 16119 / 16119（2 份清单） | 32239 / 32239（3 份清单） |
| OCR 缓存条目 / 形状正确 | 1987 / 1987 | 2027 / 2027 |
| 临时残留、错误文件名、坏 JSON | 0 | 0 |

- 可重建性：6 份 OCR 路线 dev 卷对空缓存冷跑，新生成 34 条 OCR 结果与共享缓存 34 / 34 逐字节相同；题目输出与热缓存运行 6 / 6 相同。
- 写入加固（`headless-run.mjs`）：OCR 缓存只收形状正确的条目，临时文件 + 改名，已有条目不覆盖，同键不同内容计数写入 `_run.json`。base105：新写 14、拒收 0、同键不同 0。
- 输入完整性：base105 对 635 份输入逐一核对 SHA-256，全部与 split v4 清单一致。base104 当时跳过了这一步，所以这是 P0/P1 之后第一次全量核对。
- 新增需保护的目录联接：`vce-frozen-217f975\tmp-fixtures` 下 5 个（corpus、nested、vcaa、handwriting、newcorpus）。清理时只能删除联接本身，不能递归删除。
- 仍需用户决定的三项（§7）不变。

## 9. P8 修复轮：缓存与输入（2026-12-12）

| 检查 | base105 后 | base106 后 |
|---|---|---|
| `_assets` 文件 / 哈希一致 | 15784 / 15784 | 15877 / 15877 |
| OCR 缓存条目 / 形状正确 | 2027 / 2027 | 2152 / 2152 |
| 本次运行新写 / 拒收 / 同键不同内容 | 14 / 0 / 0 | 125 / 0 / 0 |

- base106 对 635 份输入逐一核对 SHA-256，全部和 split v4 清单一致。
- 新增需要保护的目录联接：`vce-frozen-6469504\tmp-fixtures`、`vce-frozen-10e42b3\tmp-fixtures` 下各 5 个。清理时只能删联接本身，不能递归删除。
- 已提交的门禁记录里原来写着本机缓存路径，已改为只写目录名。
- §7 里三项需要用户决定的事不变。
