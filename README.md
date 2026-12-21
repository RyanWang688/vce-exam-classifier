# VCE 试卷自动分类 Demo

本整合分支的维护入口见 [ATHENA / OLYMPUS 最终交接给 Claude](docs/pie/CLAUDE_HANDOFF.md)，含冻结版本、教师工作台、私有证据迁移和教学平台接口。Production HOLD。

用 Google Gemini 验证 VCE 试卷自动切题和知识点分类的效果。这是一个单文件前端页面（`index.html`），不需要框架和构建工具。

## 本地运行

双击 `index.html` 即可打开。也可以用本地静态服务器：

```bash
python -m http.server 8000
```

```bash
npx serve .
```

然后打开 `http://localhost:8000`（`npx serve` 使用终端显示的地址）。

使用步骤：

1. 在 [Google AI Studio](https://aistudio.google.com/apikey) 创建 API Key，填入页面。
2. 上传 20MB 以内的 PDF、Word，或多张试卷图片，点击“开始分析”。
3. 检查高亮的题目，修改分类并勾选“已确认”。
4. 检查每张自动截图，必要时点“调整”重新框选。
5. 导出 JSON、CSV，或含图片的 ZIP。

> API Key 保存在浏览器 localStorage，**只能用于本地测试**。正式版见 [WIX_GUIDE.md](WIX_GUIDE.md)。

## 哪些题需要复核

模型的自评分数几乎总是很高，所以复核不靠分数，而由页面按规则判定：

- 跨知识点（`topic_fit` 为 `split`，或模型判为 `clear` 却列出了备选知识点）
- 分类表没有合适的知识点（`poor`）或判为 `Other`
- 知识点不在分类表中
- 知识点属于其他 Unit，比如 Unit 3/4 试卷出现 Unit 1/2 内容
- 题目内容可能没读准

勾选“只看需要复核的题”可以只处理这些题。没被标记不代表一定正确：测试中有一道分类表缺项的题就没被标记，所以初期建议抽查。

## 怎么判断 AI 效果

页面顶部的“已确认题 AI 准确率”是已确认的题目中，三个分类字段都没被改动的比例。导出文件保留了 AI 原值（`ai_topic` 等字段），可以用来逐题对比。

## 非 AI 模式

在左上角选择“非 AI 模式”，不需要 Key，不调用任何模型，内容不出浏览器，也没有次数限制。一份 32 页的试卷约 2.5 秒。

| 步骤 | 做法 |
|---|---|
| 切题 | 用文字坐标识别题号、Section、小问、选项和分值；Word 走同一套规则 |
| OCR | 没有文字层的页面用 Tesseract.js 在浏览器里识别，第一次要下载约 10MB 数据 |
| 校验 | 切题结果和封面的题数、总分比对；小问分值之和不等于总分时标记复核 |
| 配图 | 遮掉全部文字和答题线，剩下的图形和表格自动截取 |
| 切题截图 | PDF 和图片的每道题只显示原卷裁图：只含本题，去掉页眉页脚、页码、答题横线和大段空白，跨页的题上下拼接；多题共用的材料（Use the following information…）会放进每道相关题 |
| 裁图对账 | 切完自动逐页核对：页面上的内容要么进了某道题的裁图，要么是可以去掉的页眉页脚和续页提示；两题裁图不能重叠；去侧边竖条不能涂掉文字；裁图中间擦掉的行必须像页眉页脚或答题线。对不上的题标“裁图请看一眼”。裁得不对的题可以点“调整裁图”：拖动上下边界、前后加一页、删掉一段，或选择不擦页眉页脚，再重新裁；可一键还原自动裁图。调整后的裁图自动存进题库；题库里的试卷可以重新打开再调整。43 份试卷全量对账 0 处可疑（第 33 轮） |
| 后台数据 | 提取的文字不在页面上显示，继续用于分类、题库和导出；Word 没有页面，继续显示文字 |
| 题库 | 分析过的题自动存进浏览器（IndexedDB），页面上汇总各知识点的题数、分值和占比，并列出每份试卷。裁图、配图和原卷单独存成文件，记录里只写文件 ID（表结构见 [docs/DATA_SCHEMA.md](docs/DATA_SCHEMA.md)）。试卷可以从题库重新打开，继续审核、调整裁图；也可以单独删除。重新分析题库里已有的试卷时，老师确认、改过的分类、标的难度和手动调整的裁图都会沿用。整卷也在题库里：每份试卷一条记录，带原卷文件，标明类型（试卷 / 答案 / 考试报告）并可附上配套的答案和考试报告；切不出题的老卷和 Word 97 的 .doc 也收录，只能下载，不能在页面里审核。试卷表可以按科目、类型筛选和搜文件名。只存在这台电脑的这个浏览器里，请定期备份 |
| 手写题 | 上传前勾选“手写题”，照片或扫描的手写题目也能收录。本机去阴影、纸纹和横线，拉直，找出每一块手写（双栏也能分开），按块精确裁图（每页约 0.2 秒）；Gemini 每页看一次，判断哪些块属于哪道题、哪些是解答或无关内容，把题目转成文字和公式并分类（每页约 20–30 秒，最多 3 页同时进行）。页面上显示原手写裁图；每一块都要有去处，没归属或看不清的字会提示核对。可选“第二遍放大核对”：每题裁图放大后再认一遍（每 10 题多 1 次请求），两遍不同的提示老师看一眼。需要 Gemini（网站版由后台代调） |
| 导出 Word | 组卷结果点“导出 Word”生成 .docx（可附答案页）；“从题库选题”可以按科目、知识点、难度、题型、来源试卷和题目文字筛选，勾选后导出 Word 或加入当前试卷，可选重新编号、注明来源。真题是换好题号的原卷裁图，按原卷大小放，太长的在空白处分段；AI 出的题是可以编辑的文字，公式是 Word 自己的公式，图形是图片 |
| 搜索题库 | 分析页题库栏的“搜索题库”或“从题库选题”的搜索框：输入题干里的词或关键词（多个词空格分开，整句加引号），也能搜年份、出版方和知识点。不分大小写，公式按纯文字比较，复数和词尾变化算同一个词（derivatives、differentiation 也能搜到），常见说法互通（derivative ↔ differentiate、integral ↔ antiderivative、gradient ↔ slope 等）。结果按匹配程度排序，命中的词在题目文字摘录里标黄；没有同时包含所有词的题时，列出部分匹配的题 |
| 备份和迁移 | “导出完整题库（ZIP）”包含全部试卷、题目、图片、原卷、出题规范和审核意见；“导入题库”按修改时间合并，也能读以前导出的 JSON。换电脑、迁到 Wix 都走这个通道 |
| 网站版 | 装进 Wix 后老师登录网站使用，功能和本地版相同；题库存在网站后台、所有老师共用，图片和原卷在媒体库；Gemini Key 只在网站后台，AI 请求由后台代发；只有 Teacher 和 Admin 角色能用。步骤见 [WIX_GUIDE.md](WIX_GUIDE.md)。还没在真实网站上运行过，只在模拟 Wix 环境里测过 |
| 分类 | VCE 数学 Unit 3/4 用有序判定规则，从上往下第一条命中为准；大题逐小问判断再按分值投票；General 先按四大板块缩小范围。其他科目用关键词词典 |
| 难度 | VCAA 正式考试（2023–2025）自动取考试报告里每题的得分率：≥ 65% 简单，45%–65% 中等，< 45% 困难。NHT 报告没有统计，NHT 卷和其他试卷由老师标注；老师改过的以老师为准 |
| 批量入库 | 一次选多份 PDF / Word，按文件名顺序排队分析，每份分析完马上存进题库；页面列出每份的题数和分数，某一份出错不影响后面的。多张图片仍合成一份试卷 |
| 组卷 | “组卷”页按科目、时长、知识点、难度比例、题型从题库抽题，可换一批、换一题、删除，打印或存为 PDF（可附答案页）。裁图里的原题号会换成新题号（如 Question 7 (3 marks) → Question 2 (3 marks)），大小和位置按原题号量出来。旧版本入库的题和校内卷的 “Part A” 标题不换，打印时在上方注明新题号 |
| 出题要求 | 写一次就保存：默认规范可以直接改，也可以写一段要求让 AI 整理进规范。每次保存是一个新版本，可以载回旧版本。AI 出题时自动带上，不用每次再说 |
| 按样板出题 | 组卷页的“按样板出题”：从题库挑 1–3 道题当样板（或在题卡上点“按这题出变式”），勾选换情境、加难一步、降低难度、和另一个知识点组合、带图，选题型、分值和数量，AI 出新题，同样要核对和审核 |
| 带图的题 | AI 不画图，只给函数、坐标范围、点和渐近线，图由本地 math.js 计算后画成 SVG，和题目数据一致；算不出或看不到的图直接拦下重出。独立重做时也会拿到这些图形数据 |
| AI 出题 | 组卷时可选“题库优先，不够由 AI 补”或“全部由 AI 仿照题库新出”。AI 看真题裁图和同知识点范例出题；本地检查公式、分值、选项和是否照抄，再另开一次调用独立重做核对答案。AI 题先“待审核”，老师通过后才进题库；退回要选原因，攒够 5 条可以让 AI 据此提出规范修改，老师确认后保存。需要 Gemini Key，会产生费用 |

PDF 的公式按字形的真实坐标还原成 LaTeX：分数、根号、上下标、积分和求和的上下限、极限、矩阵（含行列标签）、分段函数、向量（波浪号、箭头、导数点）、带边框的表格。公式字体常按页重新编号，有的 PDF 还把 =、−、π、括号画成线条或轮廓，所以符号按字形图像识别。

Word 的公式直接读取原始结构，准确度最高。图片和扫描版的正文用 OCR，公式切成单个字形和字体表比对，再走同样的结构还原，所以分数、根号、上下标大多能排出来，但个别符号会认错。这类题都会标记，公式以截图为准；需要公式完全正确时请用文字版 PDF、Word，或 Gemini 模式。

除了 `Question 1` 格式，也支持校内卷常见的 `Part A: 标题`、`Part A | 标题`、`(a)` 小问和行尾 `[2]` 分值。LaTeX 排版的 PDF 同样可以还原。

能发现的问题会标记“公式请对照截图”，比如无法识别的符号、括号不配对、没用上的分数线、公式解析失败。这些检查不能发现所有错误。图里的坐标和标注不进题干，少量图外的标注可能留下。

九十年代的老卷也能切：题号写成 `QUESTION ONE (15 MARKS)`（OCR 读散、读错的也认）；整页横放的扫描件先判断方向转正；一张横纸印两页的扫描件从中间空白处切成两页再读。扫描件自带的乱码文字层不用，改用自己的 OCR。

**只支持**有 “Question 1” 这种题号的试卷，PDF、Word 和图片都可以。关键词词典主要覆盖数学，理科目前只按知识点名称匹配。

**实测准确率**（40 份 VCAA 数学试卷，详见迭代记录第 26 轮）：切题的总分全部和卷面一致。知识点的盲测结果如下，标准答案由 Claude 按 Study Design 判断，未经老师确认。

| 测试集 | 题数 | 严格（只认一个主知识点） | 宽松（跨知识点的题接受多个合理答案） |
|---|---|---|---|
| 全新盲测（文字版 PDF，10 份） | 189 | 87.3% | 96.3% |
| 第一轮盲测（全是扫描件，6 份，修过后重测，不算真盲测） | 124 | 82.3% | 93.5% |
| 训练用的 24 份（偏高，只作参考） | 500 | 91.2% | 97.2% |

严格口径还没有达到 95%。Methods 的大题最弱，一题常横跨函数、微积分和代数，主知识点本身就有争议。

## 回归检查

修过的问题都写在 `tests/regression.js` 里，改算法后要跑一遍，发现新问题时先加检查再改代码。用法写在文件开头。试卷不进仓库，只放在被忽略的 `tmp-fixtures/`。回归检查运行时换成内存题库，不会把测试卷存进真实题库。`tests/handwriting-check.js` 检查手写题（先运行 `tests/fetch-handwriting.ps1` 下载测试图片；默认只测本机部分，设 `window.__hwUseAi = true` 才调用 Gemini 并和标准答案逐题比较）。`tests/paper-check.js` 检查组卷规则，`tests/bank-check.js` 检查题库接口（升级旧格式、保存、删除、合并、导出导入）和 5000 题时的组卷速度，这两个不需要试卷文件。

## 快照清理与推送（vce-bank）

`tools/corpus/headless-run.mjs` 每次运行都在 `D:\workshop\vce-bank\baseNN` 生成一个快照。跑完后会自动调用 `tools/snapshot_housekeeping.py run`，按顺序做四件事：

1. **磁盘检查**：可用空间低于 20 GB 时打印警告。低于 5 GB 时 headless-run 拒绝开始新快照。
2. **对比**：最新快照和上一个比，结果写到 `<快照>/_report.md` 和 `_report.json`。内容有：新增、删除、修改的题目（按 `.bank.json` 判断），`.result.json` 指标，变好/变差的试卷，以及代码 commit。val 只计数，不列题目。结果文件里没有正确率字段，所以用"免复核率 = 1 − review / n"作为汇总指标。
3. **推送**：把 json 复制到数据仓库 `D:\workshop\vce-bank-data`，提交并 `git push`。数据仓库里的布局是 `bank/`、`results/`、`reports/<快照>.md/.json` 和 `CHANGELOG.md`，`.gitignore` 排除图片。
   - 数据仓库要自己先在 GitHub 建（私有）并 clone 到这个位置，脚本不会建仓库。
   - 单个文件超过 50 MB 就停止。push 失败就停止，不删除任何东西。
   - **默认不推送题目原文**：题干换成 `text_sha256`，题目改动仍然能看出来。要推原文，在 `.housekeeping.json` 里设 `"publish_full_text": true`。
4. **清理**：保留最新 `KEEP_LATEST`（默认 3）个快照。以下快照不删：`vce-bank\.keep` 里列出的、没有出现在 `vce-bank\.published`（推送成功记录）里的、2 小时内改动过的、正在运行的。`_assets` 里没有被任何保留快照引用的图片也一起删。**默认只是 dry-run**，确认后再开启真删。

图片不再复制到每个快照：它们按内容哈希写进共享的 `vce-bank\_assets\ab\<sha256>.jpg`，`bank.json` 的 `assets[].file` 指向 `../_assets/...`（相对路径，`path.join(快照目录, file)` 照样能用）。加 `--no-assets` 恢复旧行为，加 `--no-housekeeping` 跳过清理。

```powershell
# python 不在 PATH 时先设置：$env:VCE_PYTHON = "<python.exe 路径>"
python tools/snapshot_housekeeping.py run                    # 对比 + 推送 + 清理（清理按配置，默认 dry-run）
python tools/snapshot_housekeeping.py compare --latest base104
python tools/snapshot_housekeeping.py publish --backfill     # 把所有未推送的快照按时间顺序推上去
python tools/snapshot_housekeeping.py prune --dry-run        # 只看会删什么、腾出多少空间
python tools/snapshot_housekeeping.py prune --apply --keep 5 # 真删，这次保留 5 个
python -m unittest tests/test_snapshot_housekeeping.py
```

配置文件 `D:\workshop\vce-bank\.housekeeping.json`（可选）：

```json
{ "keep_latest": 3, "prune_apply": false, "data_repo": "D:\\workshop\\vce-bank-data", "publish_full_text": false }
```

脚本只删除 `D:\workshop\vce-bank\` 下直接一层的快照文件夹，不碰别的路径。

### 研发资产登记与备份（ATLAS III）

2026-12-09 的一次磁盘清理按文件夹名删掉了 `vce-bank` 里除 base100–103 以外的所有目录，冻结审计（`titan`）和测试输入（`nested`）也在其中。从那以后：

- **删除冻结**：`vce-bank\.deletion-frozen` 存在时，`prune --apply` 自动降级为 dry-run，什么都不删。这个文件只能由用户决定移除。
- **默认不删**：清理不再从文件夹名判断能不能删。快照必须在资产登记里明确是 `temp_output` 或 `regenerable_cache` 才可能被清理；没登记的、`frozen_baseline` 等一律保留。`_assets` 里没人引用的图片默认只报告，不删。
- **资产登记**：`tools/research_assets.py` 维护登记表 `D:\workshop\vce-research-vault\register.json`（类别、保护级别、备份方式、恢复状态），并生成 `vce-bank\.assets.json` 给清理脚本读。
- **备份**：不可替代的资产（冻结基准、人工复核证据、研发账本、恢复出来的证据）按 SHA-256 内容寻址复制到 `D:\workshop\vce-research-vault\objects\`，并镜像到 `%USERPROFILE%\vce-research-vault-mirror`。原始语料和封存集只记哈希，不复制、不读封存文件。
- **核验**：`verify` 重算所有对象的哈希，把最新清单完整还原到临时目录逐一比对（还原演练），检查冻结文件有没有被改，并检查 `_assets` 每个文件名是否等于内容哈希。

```powershell
python tools/research_assets.py status
python tools/research_assets.py register base105 D:\workshop\vce-bank\base105 frozen_baseline --include "*.json"
python tools/research_assets.py backup
python tools/research_assets.py verify
python -m unittest tests/test_research_assets.py
```

## 处理方式

左上角可以选择 Google Gemini 或非 AI 模式。额度核对于 2026-11-06。

| 方式 | 费用和额度 | 隐私 | 适合 |
|---|---|---|---|
| Google Gemini | 免费层 `gemini-3.6-flash` 每天 20 次；付费最低预存 5 美元 | 免费层可能用于改进产品；付费不会 | 需要判难度，或图片里的公式要转成文字时 |
| 非 AI 模式 | 免费，没有次数限制 | 不出电脑 | 有题号的 PDF、Word 和图片，校内卷，大批量 |

## 支持的文件

| 格式 | 配图 | 页码 | 注意 |
|---|---|---|---|
| PDF（文字版、扫描版） | 定位后裁剪 | 有 | 不限制公式类型 |
| Word（`.docx`） | 直接取内嵌图片 | 无 | 见下方 |
| 图片（PNG、JPG、WebP 等） | 定位后裁剪 | 有 | 每张算一页，见下方 |

上传图片时可以一次选多张，页面按文件名的自然顺序排页（`page2` 在 `page10` 前），所以请按顺序命名。大图会缩到长边 2200 像素再发送。iPhone 的 HEIC 不支持，请先转成 JPG。照片模糊、倾斜或有阴影都会影响识别，能用 PDF 时优先用 PDF。

Word 文档有这些限制，遇到时建议另存为 PDF 再上传：

- MathType 等旧式公式读不到内容，Word 自带公式没有问题。
- EMF/WMF 图片、Word 原生形状和图表取不到，可以手动上传替换。
- 脚注不会读取，页眉页脚只读取文字。

旧版 `.doc` 不支持。

## 题目配图

分析分两轮：

1. 第一轮用 PDF 切题分类，同时记录每张图在哪一页。
2. 第二轮用 PDF.js 渲染含图页面，让 Gemini 返回边界框，浏览器再按边界框裁剪。

第二轮每个含图页面发一次请求，这样边界更准，但请求次数较多，用量已计入页面统计。Gemini 免费层按模型计算每日额度，2026-11-06 实测 `gemini-3.6-flash` 每天 20 次请求，在太平洋时间午夜重置（墨尔本时间约晚上 7 点）。一份图多的试卷约需 10 次请求，所以免费层每天大约只够 2 份，批量处理建议开通付费。定位失败不影响分类结果，可以点“重新定位图片”只重跑未完成的页，或手动框选。

- 关闭左侧的“自动截图配图”后，每份试卷只用 1 次请求，配图可以稍后再定位。
- 模型给框后，页面会用 PDF 文字层在本地修正边界，不额外消耗额度。扫描件和图片不做这一步。

| 导出格式 | 图片 |
|---|---|
| JSON | 以 base64 内嵌在 `figures[].image` |
| CSV | 只写文件路径，图片在 ZIP 里 |
| ZIP | `questions.json`、`questions.csv` 和 `figures/` 文件夹 |

截图来自试卷原件，公开使用前请确认版权许可。

## 题目来源

每道题都带来源，方便以后统一入库：

| 字段 | 说明 |
|---|---|
| `source_id` | 题目唯一 ID，由出版方、年份、试卷名、类型、Section 和题号生成 |
| `source.label` | 给人看的来源，如 `2024 VCAA Physics Written Examination Section B Q1` |
| `source.publisher` / `paper_title` / `paper_type` / `year` | 可筛选的结构化字段 |
| `source.page` | 题目在 PDF 里的起始页 |
| `source.adapted_from` | 卷面标注的改编来源，如 `2022 SM Exam 1` |
| `source.file` / `file_sha256` | 原文件名和文件指纹，用于追溯和识别重复文件 |

AI 识别的来源可以在结果页修改，修改会应用到全部题目。修改会改变 `source_id`，请在入库前确认好。

## 默认模型

默认使用 `gemini-3.6-flash`，页面上可以修改。核对日期为 2026-11-06：

| 模型 | 状态 | 付费价（美元 / 百万 Token，输入 / 输出） |
|---|---|---|
| `gemini-3.6-flash` | 稳定版 | 0.75 / 3.75，2027-01-01 起 1.50 / 7.50 |
| `gemini-3.8-flash` | 最新 Flash | 0.75 / 3.75，2027-01-01 起 1.50 / 7.50 |
| `gemini-3.5-flash-lite` | 稳定版 | 0.30 / 2.50 |
| `gemini-3.1-flash-lite` | 2027-05-07 下线 | 0.25 / 1.50 |

## 分类表来源

分类表来自 VCAA Study Design（Mathematics 2023 起，Physics 和 Chemistry 的 Units 3/4 2024 起，Biology 2022 起）：

| 科目 | 范围 |
|---|---|
| Foundation、General、Methods、Specialist Mathematics | Units 1/2 和 3/4 |
| Chemistry、Physics、Biology | Units 3/4 |

- 有内容小标题的知识点使用原文；Foundation 和 Methods 原文大多只到 Area of Study。
- Mathematical Methods Units 3/4 的微积分和概率统计，是按文档内容再细分的。
- `Hypothesis testing for a population mean` 是原标题的缩写。

如果你在页面上改过分类表，浏览器会继续使用你的版本。想用新版请点“恢复默认”。

## 项目结构

```text
index.html            主页面（本地版；加 ?host=wix 或由 Wix 加载器打开时是网站版）
WIX_GUIDE.md          装进 Wix 网站的步骤
wix/backend/          Velo 后端：vceCore.js（逻辑）、vce.web.js（接上 Wix 接口）
wix/public/           页面代码和题库页面之间的消息转发
wix/pages/            Velo 页面代码
wix/html/loader.html  粘贴到 Wix HTML 组件的加载器
docs/DATA_SCHEMA.md   题库表结构
docs/ITERATION_LOG.md 迭代记录
tests/                回归检查、组卷检查、题库检查、模拟 Wix 环境（tests/wix-mock/）
```
