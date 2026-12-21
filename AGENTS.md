# AGENTS.md：开发和测试规范

给在这个仓库里工作的人和 AI 助手看。改切题、文字提取、公式还原、分值、裁图、分类的代码前先读完。

## 不能做的事

- **仓库是公开的。** 试卷原文件、答案、考官报告、题目文字、题目裁图、离线题库都有版权，只放在本机（`tmp-fixtures/`、`D:\workshop\vce-bank\` 等被忽略的目录），不能提交。仓库里只放代码、文件名级别的清单、题号和分值这类结构化标注。
- 不针对某个文件名、某个出版商、某一道题写死规则。修的必须是一类排版、OCR、公式结构或题号写法的问题，并说明这一类还有哪些卷子受益。
- 不能用算法自己的输出当标准答案。总分对上、字符数守恒、公式能渲染，都不等于内容正确。
- 量不准的指标写“未验证”，并写清楚打算怎么测。不估计，不推测。
- 不调用付费 API、不用老师的 Key 做批量测试，除非用户明确同意。

## 数据集

- 训练语料按“试卷家族”（同一出版方、年份、第几卷；同一份卷子的不同版本、答案、考官报告属于同一家族）划分：**开发集 70%、验证集 15%、独立盲测集 15%**。脚本 `tools/corpus/split.py`，固定种子，清单在 `tools/corpus/split-*.json`。
- 开发前已经逐份看过的卷子（`tools/corpus/seen.txt`）所在家族一律归开发集。
- **开发集**：找错误、定位原因、改算法、加规则。
- **验证集**：每一轮改完后跑一次，看整体效果。不逐份调试验证集的卷子；如果某个错误必须看原卷才能理解，把那份卷子所在家族移到开发集，并在迭代记录里写明。
- **盲测集**：只在阶段性验收时跑。不看单份结果、不据此改代码。一旦根据盲测结果改了算法，这批卷子就不再是盲测，要在迭代记录里注明并换一批新卷子。
- 现有语料在建立划分前已经整体参与过规则开发，盲测集只能算“准盲测”。真正的盲测需要从未用过的新试卷。

- 划分清单 `tools/corpus/split-2026-12-01.json`（v1）**已冻结**，不能重新划分或随意调整。允许的变更只有两种，都要写进迭代记录：验证集里需要看原卷才能定位问题的家族移到开发集；查出跨集合的重复卷（数据泄漏）。盲测集一旦用于调试就作废，另建新的。
- **任何变更都发新版本清单，旧清单和旧报告原样保留**，不能在原文件上改。当前版本：`split-2026-12-01-v2.json`（第 43 轮，13 份重复卷移入开发集，原因和每份的匹配对象写在清单的 `changes` 里）。之后的评估一律用最新版本，报告写明用的是哪一版。
- **泄漏检查**：`tools/corpus/near_dupes.py --images` 按题目文字片段和页面缩略图比较所有卷子（跨年份重印、改名转存、同卷不同文件）。不同集合之间相似度 ≥ 0.5（文字）或 ≥ 0.92（图像）的算泄漏：非开发集的那份移入开发集（`resplit_leaks.py` 生成新清单），只出不进盲测集。加入新卷子、建新盲测集之前都要先跑一遍。
- **输入类型**：清单里每份卷子有 `input_type`。SACE（南澳）等算法不声称支持的格式标为 `unsupported:*`，**不删除**：报告同时给“全部输入”和“VCE 支持范围”两组数，不能只报后者。
- **盲测集在最终验收前不得用于错误分析、人工调试或规则优化**，也不看单份结果。
- **NEAP、TSFX** 几乎全部在开发集，MAV 老卷也大多在开发集，它们的指标不代表新卷子的表现；要另找没用过的这几家卷子补充（见 `docs/eval/README.md` 已知局限）。
- 泛化能力用“未知出版方”视角衡量：开发集里一份都没有的出版方的卷子单独统计（`evaluate.py` 自动分组）。现阶段评估完成后，再做逐个出版方的 Leave-One-Publisher-Out：每次把一家出版方的卷子全部当作未见数据，检查规则改动是否只对这一家有效。

## 结果版本和续跑

- 每批结果都要记录生成它的代码版本：`__corpusRun({ version: '<git 提交号>' })`，每份结果带 `version`；评估时用 `--commit` 写进报告和 `docs/eval/history.json`。**不同版本的结果不能混在一起统计**；同一结果目录里出现多个版本时，报告会列出来，必须先补跑。
- 批量跑支持断点续跑：同一版本已经完成的卷子自动跳过，不用重算。阶段性验收必须用同一个冻结的代码版本把验证集和盲测集完整跑一遍。

## 标准答案（Ground Truth）

- 结构标注放在 `tests/groundtruth/validation.txt`、`holdout.txt`（写法见文件开头）：每题的 Section、题号、小问编号、分值、科目，以及来源（文字层 / 页面图像 / 封面）。只有结构，没有题目文字，可以进仓库。
- 扩充标注的优先级：小问级别（`parts: complete`）> 老旧扫描件和没有文字层的卷子（看页面图像标注）> 复杂排版。每份都要和题号行分值、每题 Total、封面总分核对一致。
- 题目文字、公式的标准答案含原文，只放本机 `tmp-fixtures/groundtruth-text/`。
- 标注必须对照原卷（文字层或页面图像），不能从算法输出复制。标注人和日期写进文件；AI 标注的要注明“未经老师复核”。

## 每一轮迭代

1. 在开发集上批量跑（`tools/corpus/corpus-run.js`），自动找出切题、文字、公式、图表、分值的问题。
2. 对照原卷找到根本原因，把错误归类。
3. **改代码之前**先把能复现问题的卷子写进回归检查（`tests/regression.js`，只写文件名、题数、分值、公式片段）。
4. 改算法，优先通用的解法。
5. 跑全部回归检查（`tests/regression.js`、`tests/paper-check.js`、`tests/bank-check.js`，涉及手写的还有 `tests/handwriting-check.js`），不能有退化。
6. 跑验证集，用 `tools/corpus/evaluate.py` 和修改前的基准比较。
7. 在 `docs/ITERATION_LOG.md` 记录：轮次和日期、修改前基准、问题和根本原因、改了什么、新增的回归检查、前后指标、耗时变化、没解决的问题、下一轮计划、对应提交。指标写进 `docs/eval/history.json`，报告在 `docs/eval/`。
8. 测试都通过、指标没有变差，才提交并推送到 GitHub。提交说明以 `Co-Authored-By` 行结尾（见各轮记录）。

## 指标

每次评估都要按出版方、年代、文件格式、扫描情况、第几卷分组报告，不能只给总体平均。`tools/corpus/evaluate.py` 对照标准标注计算：主问题 Precision / Recall / F1、小问识别准确率、分值准确率（按题、按小问）、整卷总分匹配率、科目准确率、平均处理时间、失败率、人工复核率。

**不能只优化题数和总分。** `tools/corpus/content_eval.py` 以原卷本身为参照（pdfplumber 读文字层、python-docx 读 Word 和 OMML 公式，不用算法输出）测内容质量，每轮和结构指标一起报告：
- 裁图完整性（文字版 PDF）：题目区域里的文字有多少落在题目裁图里、有没有被两题重复裁、每题裁图后面有没有漏掉的内容。
- 正文 CER / WER（文字版 PDF 和 Word）：只比较 3 个字母以上的英文词，去掉函数名和 mark/question 等结构词。
- 公式结构一致率（Word 的 OMML 公式）：分式、上下标、根号、括号、运算符逐个结构比较。

仍然**未验证**、报告里不给数值的：扫描件 CER / WER（需要人工转写）、PDF 公式（文字层没有公式版式）、公式完全语义等价（需要 CAS）、图表提取完整性、知识点严格准确率。补测方法写在 `docs/eval/README.md`。

## 阶段性目标（研发目标，不是现状）

| 指标 | 阶段目标 | 最终目标 |
|---|---:|---:|
| 主问题切分 F1 / 召回率 | ≥ 99.5% | ≥ 99.9% |
| 小问识别 | ≥ 98% | ≥ 99.5% |
| 分值提取 | ≥ 99% | ≥ 99.9% |
| 整卷总分匹配 | ≥ 98% | ≥ 99.5% |
| 裁图完整性 | ≥ 99% | ≥ 99.9% |
| 文字版 PDF 字符准确率 | ≥ 99% | ≥ 99.9% |
| 高质量扫描件文字准确率 | ≥ 95% | ≥ 99% |
| 数学公式语义正确率 | ≥ 98% | ≥ 99.5% |
| 图表提取完整性 | ≥ 98% | ≥ 99.5% |
| 知识点严格分类 | ≥ 95% | ≥ 98% |
| 支持范围内整卷处理成功率 | ≥ 99% | ≥ 99.9% |

不能为了达标改统计口径、隐藏失败、降低测试难度，或把没验证的数据算成功。达不到时先用实验找出瓶颈，再研究替代方案。

## 长期研发原则（第 45 轮起）

- **以实测选方案**：同一开发集 / 验证集上对比候选方案（准确率、吞吐量、资源），选最优的；投入多少历史开发时间不是保留旧实现的理由。连续几轮没有提升就换方向或重做关键模块。
- **按输入选处理路径**：原生文字 PDF 用文字、字形和坐标；扫描件做预处理、版面分析和 OCR；轮廓字 PDF 自动转 OCR；Word 直接读 XML / OMML / 表格；MathType、手写、复杂公式、图表各有专门流程。简单问题不用昂贵方法，复杂问题不用低质量方法。
- **数学保真**：正负号、上下标、分式、根号范围、积分上下限、矩阵、向量、分段函数、定义域、不等式与集合、概率式、三角函数、图表标注都要能结构级 / 语义级评估。区分格式差异、等价写法和真正的错误；有限点数值检验不能当作等价证明。解析不可靠的内容保留原始裁图、标记不确定并进复核，不猜、不改原题。
- **系统性错误分析**：每轮先用 `tools/corpus/error_analysis.py` 在整个开发集上自动发现、聚类、统计影响面和严重度，按收益（影响卷数 × 严重度）选任务；低频边缘问题进 backlog。
- **批量跑卷用无界面并行**：`tools/corpus/headless-run.mjs`（无头 Chrome，多实例共享任务队列，按文件指纹续跑，记录配置、机器、吞吐量和内存到 `_run.json`）。浏览器前台跑卷会被后台限速，耗时不可比，不再用于正式评估。并发数按实测基准选，不是越多越好。
- **可追溯**：每次实验都有 Git 提交、数据集清单版本、算法版本、运行配置（`_run.json`）、测试环境、前后指标、新增和历史失败、复现方法、性能和资源记录、已知局限。历史报告和原始成绩不覆盖。评估方法有问题时先修评估，再用统一口径重算历史基准。
- **解耦**：解析引擎逐步和界面、题库存储、AI 服务分开，为以后的大规模题库、公式语义搜索、RAG 命题、多模型出题、独立数学验证、教师反馈和 Wix 集成留接口。
- **只在这些情况停下来问**：缺权限、要付费服务、超出成本限制、不可逆的数据操作、自己解决不了的重大问题。其余每轮验证通过就提交推送，自动进入下一轮。

## 不能弄坏的功能

题库（本地 IndexedDB 和 Wix）、搜索、组卷、导出 Word / PDF、导入导出 ZIP、手写题、Wix 迁移。改动涉及这些时跑对应的检查，界面改动遵守现有样式。

## 环境备注（Windows）

- git 不在 PATH 上，用 GitHub Desktop 自带的：`$env:LOCALAPPDATA\GitHubDesktop\app-*\resources\app\git\cmd\git.exe`。
- Python 用 `-I` 运行；读取语料的脚本不要放在语料目录里运行。
- `index.html` 和 `README.md` 是 LF 换行，`tests/regression.js` 是 CRLF，改文件时保持原样。

## Mathematical Intelligence Engine (`engine/`) 永久工程约束

针对独立数学智能引擎子系统（`engine/`，当前研发分支 `feature/mathematical-intelligence-engine`），须额外遵守 [engine/AGENTS.md](engine/AGENTS.md) 的 **Permanent Engineering Mandate**：
- 以世界一流工程质量、数学严谨性、VCAA 教学专业性与生产可靠性为永久标准；严禁临时补丁、降低验收标准或针对测试集硬编码。
- 严格区分 **已实现 / 离线确定性验证 / 模拟验证 / 独立真实语料验证 / Unverified（真实验证未执行）**，不得将模拟结果包装为生产验收通过。
- **Local-First & 配额治理**：外部 AI 属于稀缺认知资源，能由确定性数学引擎、VCAA 知识库、结构化记忆与本地 RAG 完成的工作禁止消耗外部 API；未经明确授权不得调用付费或受限免费额度 API。
- 明确区分持久化结构化记忆、检索增强（RAG）、参数化符号合成与真实模型权重训练；严格执行解析质量门禁与盲测隔离，并保持与主解析引擎的稳定数据契约对接。

## VCE shared corpus · CC1 · ATHENA

(Applies only inside the ATHENA author worktree. The unified branch `feature/olympus-unified-adaptive-platform` is maintained by Claude under the TITAN corpus role; roles are never borrowed across engines.)

Only for RyanWang688/vce-exam-classifier on feature/pedagogical-intelligence-engine. For VCE corpus tasks read D:\workshop\vce-central\bin\CONTRACT.md first. From the project run D:\workshop\vce-central\bin\corpus.cmd ATHENA status and use that role only. The tracked fallback instructions are tools/central_corpus/CONTRACT.md. Use only verified authorised Dev objects. Never bypass the gateway, open sealed material or answer keys, upload protected content, or change frozen assets. Independent evaluation must be isolated from all corpus retrieval. If unavailable or mismatched, fail closed. Production HOLD.

Automation must use D:\workshop\vce-corpus.cmd for reliable exit codes, with the same assigned role and arguments. The original bin\corpus.cmd status is for interactive discovery only. Require valid JSON with the expected role and version. On any failure stop.
