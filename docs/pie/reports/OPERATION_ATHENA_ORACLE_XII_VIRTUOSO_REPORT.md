# ORACLE XII · VIRTUOSO

2026-12-13 · Mathematical Methods Units 3 & 4 · 内部校样 · Production HOLD

## 先看成品

启动教师工作台后访问 [教师校样台](http://127.0.0.1:8765/methods)。本机工作树下的交付目录为 `output/pdf/virtuoso-press/`。只以此版为本次审查对象。较早的试验文件留作失败证据，不应发放。

| 文件 | 页面 | 用途 |
|---|---:|---|
| student/exam-1.pdf | 9 | 8 道书面题 40 分，禁用技术工具 |
| student/exam-2.pdf | 18 | A 部分 20 题各 1 分，B 部分 5 题共 60 分 |
| student/reference.pdf、student/response.pdf | 各 1 | 自编公式选页和 20 行答题卡 |
| teacher/marking-1.pdf、teacher/marking-2.pdf | 4、7 | 100 个书面题逐分节点，20 个选择题答案和解释 |
| editable、proof、review.json | — | 可编辑 Typst、Poppler 灰度校样、源稿及 PDF 哈希和逐页灰度摘要 |
| visible | 29 | 仅学生卷和附页的 216 dpi 可见像素，交保管方之前仍须隔离 |

重建六份 PDF 与交付文件逐字节相同。页面 QA 对此次印张有效，教师修改源稿后必须重审。出版流程没有正式演示或生产准入权限。未实际打印纸张，未取得独立教师、客户或学生评价。

## 目标纠偏与实测

此前的 LOGOS 先选定两组三角函数，再匹配固定问法。验证器只接受单页、14 行特定句式且排除图形。固定坐标写字与行级正则互相依赖。已有的公式学习和算子验证缺少印张这一最终约束。24/24 与 SymPy 持平没有证明教学效果提升。旧本机 student-only/01.pdf 确为单页 Helvetica 与 Helvetica-Bold，连续文本函数、短横线和行尾分值。旧档继续供回归。

现在作者侧用结构化题目、小问、评分义务、分值和图像函数生成 Typst 数学源码，行内与展示式使用原生数学排版、OpenType MATH、按内容流动的网格、不可拆分小问、指定续页和答题线。坐标只在图形空间按比例计算。旧验证器未放宽。新版独立预检是另一个有限域，不能用老测试认证新排版。

同一带积分上下限、平方、根式和嵌套分数的表达式分别用 Edge 159 原生 MathML 和 Typst 0.14.2 编译。两个灰度印张均可读，PDF 均有可提取字形。Edge 嵌入 Cambria Math，14952 字节，单次打印调用 146 ms。Typst 嵌入 NewCMMath Book，7383 字节，单次约 22 ms。浏览器启动与 DOM 构建未计入，样本只有一次，不能据此推导性能排名。两者文字提取的积分界顺序相反。选择 Typst 的依据是跨页控制、离线内置字体、可编辑源码和通过 Python 返回字节的能力。MathML 保留作数字语义与浏览器方向。LaTeX 未安装，没有宣称跑过基准。源码仍有手写数学标记，未建立通用 MathIR 无损转换，也未通过屏幕阅读器认证。

授权核查依据为 [typst-py Apache 2.0](https://pypi.org/project/typst/0.14.2/)、[Libertinus OFL 1.1](https://github.com/alerque/libertinus)、[New Computer Modern 各字面许可](https://ctan.org/pkg/newcomputermodern)。本次读出的 NewCMMath-Book 嵌入子集标注 GUST Font License。关闭系统字体，未分发字体文件。Edge 对照仅在本机进行，遵守 [Microsoft 字体嵌入说明](https://learn.microsoft.com/en-us/typography/fonts/font-faq)。使用现有 Playwright 和浏览器。TITAN 离线探针依赖 pdfjs-dist 3.11.174 Apache-2.0、KaTeX 0.16.11 MIT 和 commander MIT，核对了包元数据。历史 PDF 检查依赖 PyMuPDF 与 Poppler 仅限此本机研究环境，分发或商业服务前须完成 AGPL、GPL 及相应商业许可复核。没有付费调用、模型下载、字体购买或源卷外发。

## 从原卷到创作

使用 [VCAA 考试说明页](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods) 的 [2025 年 3 月第 3 版规范](https://vcaatestenvprod.prod.acquia-sites.com/sites/default/files/2025-04/mathmethods-specs-w.docx) 和 [课程规划](https://vcaa.vic.edu.au/curriculum/vce-curriculum/vce-study-designs/mathematical-methods/planning) 校准。只查公开行政规范，未由网页读取考试卷、评卷报告或答案。采用 2026 练习条件，阅读各 15 分钟、书写 1 和 2 小时，第二卷允许指定技术工具与一本装订参考资料。2027 受限 CAS 另需审核。自编公式页并非完整官方公式表。两卷兼顾函数、代数、微积分和概率统计。尚无课程逐条认证。

CC1 cc1-d7190edc0269-40731c7fc171，ATHENA 唯一角色，36 份、28,840,670 字节，Split v4 未改。virtuoso_study.py 通过 authorised() 在内存逐卷分析，以下为页面指标，不能换算成深读题数。

| 页级信号 | Exam 1 | Exam 2 |
|---|---:|---:|
| 卷、页 | 18、294 | 18、510 |
| 命中题号或分值的候选页 | 198 | 400 |
| 其中含视觉指示词、现实单位词 | 73、24 | 215、83 |
| 有大型多段矢量结构候选 | 48 | 107 |
| 同页识别五个选项标签 | 0 | 128 |
| 右栏分值至下一标号中位距 | 119 pt，169 处 | 113 pt，334 处 |

将较频繁的图像条件与实际单位放在第二卷，题干先定义时间和可用区间，再在续页改变边界。第一卷强调精确值、根的筛选和可手算参数。约三行作答空间对应约 111 pt，复杂论证增加行数。选择题把复合顺序、端点、条件分母、尾部和方差误作标准差等错误作为干扰。图形由同一连续坐标变换生成，曲线采样 161 点，另画刻度和阴影。导数图给零点及截距，正弦图给周期，阴影图给顶点与截距，移除这些图会丢失必要数据。未自动学得全卷命题语言，以上为研究者根据证据制定的约束。

第一卷第二题用判别条件筛选二次函数，由目标和前置事实搜索五分路径。零点、符号与积分，配方、值域与逆函数，以及顶点、正交点条件与根和形成三条不同路径。第二卷 B2 可在 27 至 31 升间改变容量并反推最迟开阀时刻。版本号同时改变选择题顺序中的选项排列。其余内容以本次作者设计的原创候选为主。不是开放式整卷创造。定制入口不会假装理解任意自然语言，也不保证每个版本号都产生不同数学对象。难度仅为研究估计。低阶示例为直接求导，中阶为导数图恢复后积分，高阶为对累计量峰值建立约束、在同批抽样中识别依赖、由切线截距的极大值确定参数范围。

CC2 新增 0。沿用 ORACLE-XI-CC2-request.json，请唯一保管方核对来源、使用权、近重复与家族、混合文件、答案隔离、对象哈希、角色和到期或撤销清单，签发新的不可变许可，分离教师材料与求解进程。未读取未签发候选。独立物理灾备没有新增证明。

## 成品验收记录

所有 40 页经 144 dpi 灰度墨迹检查和独立 Poppler 灰度渲染，查看全部拼版并放大风险页。右栏分值换行、初稿部分下标吞入自变量、坐标文字压线、分段条件空隙不足均有修订。末次修订后逐页比较 Poppler PNG，35 页字节相同，另复核下表的 5 页。页号为各文档物理页序。缩略图与选页放大不能排除所有细微视觉缺陷。

| 文件 | 页别与复核内容 |
|---|---|
| 第一卷 | 1 封面与限制，2–3 导数和根，4 草图轴，5 条件概率，6 导数图与三小问，7 定义域，8 分段条件重新分隔并放大，9 判别式与原点 |
| 第二卷 | 1 封面，2–7 每页三题与五选项，8 置信区间与周期图，9–10 阴影和约束，11–12 进排水与开阀，13–14 两批种子，15–16 高度与持续时间，17–18 指数函数和切线。18 页修正函数下标后放大 |
| 第一卷教师稿 | 1 导数与面积，2 调整极小值坐标标注并放大，3 导数图和对数，4 密度与参数。每页两题 |
| 第二卷教师稿 | 1–2 每页十个选项解释，3 面积，4 开阀函数下标修正，5 抽样，6 高度，7 切线函数下标修正。4、7 放大 |
| 附页 | 公式页核查二层分式与积分，答题卡核查 20 行五列 |

print_review.py 对最终字节检查字体嵌入、非法文本、隐藏文字模式、墨迹、图层、页边界、坐标刻度与曲线采样。放置标签和插图允许使用真实数学布局。局限包括相邻墨迹掩盖缺字、未识别的字形映射错误、一般曲线和遮挡未完全覆盖。实际负例中隐藏文字被拒绝，指数降低到基线也被面积题读取器拒绝。未对所有合法写法建立通用等价测试。

**数学复核分层**

- PDF 局部复算仅接收学生字节。面积题从指数高度和系数恢复零点 1、7，按 Simpson 法得 72。导数图拟合系数为 1、−4、3，阴影图为 −0.25、0、4，周期图与周期 4 的正弦曲线一致。仅局部规则支持。
- 作者侧核算及 SymPy 对照覆盖部分导数、积分、判别式、优化、水箱五种容量、混合概率、观景时长边界和切线截距。关键核算有原始峰值 79/3、30 升最迟开阀 11/15 分钟、混合接受概率 0.617184。选择题按印张逐题对照键位，自动检查五项标签和不同源码，未完成全部干扰项的一般数学等价证明。
- 实际三方数据通路见 [CONVERGENCE 审查](CONVERGENCE_ATHENA_ARCHITECTURE_REVIEW.md)。学生卷经 TITAN 读取，NEXUS 消费归档记录，ATHENA 处理依赖失效。小问恢复从 0/45 提升至 45/45，但语义解析仅 182/185，仍有误读风险。首轮 184 个出现的记录与最终版分开。正式独立整题 0/10，原创性未审定。冻结学生图页时没有向外发送任何文件。
- 86 项工程回归全部通过。独立人审、盲测和商业发布仍阻塞。新旧作品版式与内容不同，不能把差异归因于排版器一项。

**盲评方案**　由保管方在许可范围内分层抽取同考型、主题、分值和技术条件的授权历史题、旧版、新版及教师自拟题。两名独立教师分别盲排、打分并记录信心，分歧交第三人。先用统一排版评数学，再用去标识原版评印刷，按题随机顺序轮换，两轮不得泄露来源。数学正确、课程适切、语言、创造性、情景、视觉、认知、结构、评分、出版、原创性证据各 0–4 分，0 为已证实严重缺陷，2 为须修订，4 为可直接使用。证据不足单列，不计满分。报告逐维配对差、区间及评审一致度。错误、漏条件、答案泄露、未证实来源或重大印刷缺陷独立否决。尚未执行教师盲评。

## 复现

Windows PowerShell，从 ATHENA 工作树运行，沿用本机已有的 Python 3.13、SymPy、PyMuPDF 2.2 和 Node、Playwright、Edge。新环境需要单独恢复原运行时。输出只用新目录，已有正式目录时直接校验。冻结准备和独立评估应分进程与权限域。不要向求解方传递 review.json、Typst、种子、路径、记录、评分稿或作者表示。

```powershell
$mie = 'D:/workshop/vce-math-intelligence'
$py = "$mie/engine/.venv/Scripts/python.exe"
$runtime = "$env:TEMP/athena-oracle-ii-runtime"
$pub = "$env:LOCALAPPDATA/athena-publishing-1"
# 仅在新环境单独安装
if (!(Test-Path $pub)) { uv pip install --python $py --target $pub typst==0.14.2 }
$env:PYTHONPATH = "$PWD/pie/src;$runtime;$pub"
$env:PYTHONUTF8 = 1
$edition = 'output/pdf/virtuoso-press'
if (!(Test-Path $edition)) { & $py -B pie/tools/publish_methods.py $edition --focus area --capacity 30 --seed 17 }
Get-FileHash "$edition/student/*.pdf"
if (!(Test-Path "$edition/visible")) { & $py -B pie/tools/freeze_visible.py "$edition/student" "$edition/visible" }
& $py -I -B pie/tools/verify.py $mie -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
# 仅在未启动时运行，浏览器访问 /methods
& $py -B pie/tools/studio.py
```

独立的本地开发研究步骤先读取 D:/workshop/vce-central/bin/CONTRACT.md，按 AGENTS.md 以 ATHENA 运行交互检查和自动 verify，任何不符停止。随后运行 `& $py -B pie/tools/virtuoso_study.py`。独立评测时禁止执行此步。

```powershell
$deps = "$env:LOCALAPPDATA/athena-titan-v1"
if (!(Test-Path $deps)) { npm install --prefix $deps --ignore-scripts --omit=optional --no-fund --no-audit --save-exact pdfjs-dist@3.11.174 katex@0.16.11 }
$env:NODE_PATH = "$deps/node_modules;$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
$bank = "$deps/run-$([guid]::NewGuid())"
node pie/tools/titan_roundtrip.cjs $bank revised
if ($LASTEXITCODE) { throw 'TITAN stopped' }
& $py -I -B pie/tools/verify.py $mie tools/convergence.py $bank
node pie/tools/mathml_trial.cjs "$deps/mathml-$([guid]::NewGuid()).pdf"
```

10 pt 版对照通过将 assemble() 的学生卷源稿中 text(size:12pt,m) 替换为 text(size:10pt,m)，调用 render 写入新的 output/pdf/virtuoso-small/student 下同名文件，另给全新输出目录运行 titan_roundtrip.cjs 的 control 模式。两组均固定完整 SHA。主版本默认运行时不访问中央语料。兼容实验仅用原创数据。对照文件不能替代正式基准。

开发分支 feature/pedagogical-intelligence-engine。出版及联调 9a58b2e，工作台 847c8dd，版本与撤回 4060cdf，各次均推送并核对远端。用 git log -1 --format=%H -- docs/pie/reports/OPERATION_ATHENA_ORACLE_XII_VIRTUOSO_REPORT.md 查询报告提交。回滚可用历史软件版本 f62cdbc 独立运行旧工作台，保留全部冻结资产、签发限制及失效记录。
