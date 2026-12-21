# ORACLE XIV · OLYMPUS

2026-12-13 · Mathematical Methods 3/4 · ATHENA · DEVELOPMENT · Production HOLD

## 核心结果

给定三张以前没有登记的七元函数表，程序自行选择复合顺序、等式右侧、所求函数和逐条反例。要求三条条件各有四个候选输入。把复合长度限制为二时搜索失败，放宽为三后得到一道 7 分调查题。它与整卷独立计分。输入由研发者给出，未提供方程组、标准答案、目标输入或求解步骤。这是开发实验，尚未接受陌生教师的外部盲评。

根本问题是只检验“能否求出未知量”会接受冗余推理。例如两个不同的候选输入可以有同一个目标值。这时识别输入所需的证据可能对目标毫无作用。GENESIS 曾在多项式线性观测中研究最小证据。本轮把观测改为状态集合上的函数，按相同输出取原像。联合原像必须为单点。每次删去一个条件，剩余原像上目标函数须至少有两个不同输出。证明来自穷举和次数上界。主动拒绝能直接读出目标的候选，也因此放弃了不能唯一识别状态但仍能确定目标的合法题目。

### 三种实际构造

* 第一卷第 5 题。从 x 次数 0–3、k 次数 0–2 的单项式中选三至四项，组合成带参多项式。程序尝试函数值、斜率和积分，将其中两项变为线索，一项变为预测目标。印出的函数是 f(x) = −kx³ − k²x − 2k。f(−1) = 2 给出 {−1,2}，f′(0) = −1 给出 {−1,1}。共同解 −1，区间 [−1,1] 积分为 4。若分别漏掉第一、第二条，另可得 −4、−8。搜索只取 −3 到 3 的整数证人，每条线索是非常数至多二次式，两个不同实根穷尽全部解。每个入选计划再用五点差分与 Simpson 求积复核七个参数值，这里对三次及以下多项式精确。没有调用通用求解器。
* 第二卷 A20。六个等概率输入，两张有限函数图分别决定复合事件。读图得到给定事件 {1,2,4,5}，同时满足的只有 4，故选 C，概率 1/4。软件试移第一幅图的第一点使其输出为 1，概率变成 3/4。只将第二幅图第一点改到 2，概率变成 1/2。两个干预分别以原图为起点。干扰项来自反向条件化、用联合概率代替、忽略条件以及取条件补集。要求五个有理数两两不同，且任一图都存在单点改动改变答案。学生字节检查从坐标轴、刻度、图点、条件式和分数线回读 C，再与作者侧核对。只支持该印刷语法。
* 额外调查题。以函数表为新定义，广度优先枚举复合，把在全部输入上相等的程序合并，消除多种写法造成的虚假多样性。软件选取 h(g(x))、h(g(f(x)))、h(f(g(x)))，右侧依次为 3、3、2，所求 g(f(x))。由学生 PDF 单独读取表格、方程及目标，重算得到 x=4，答案 3。依次撤掉各式时，x=5、3、2 分别使答案变为 6、1、6。附加双图题也通过同一原像搜索构造。新定义须为同一有限集上的二至三个全函数，集合大小 4–9。条款数量、算子、语言、版式和评分动作均由人设计，程序找到了组合与证据。尚不能从任意数学教材自行获得新算子。

## 对照与失败

同一生成器下用种子 0–11 和函数值、斜率、积分三种目标作 36 次配对开发试验。每次至多尝试 96 个候选多项式。目标和种子在研发时已知。没有外部冻结或教师标注。与 XIII 的运动 34/40 不可相加或作增长率比较。

| 比较 | 结果 | 限制 |
|---|---|---|
| 每种子只用首个至少可完成一种目标的多项式 | 14/36 | 已给予基线可行性预筛 |
| 对指定目标继续搜索并做作者复算 | 36/36 | 并非逐题出版或独立正确率 |
| 两条、三条、四条必要条件的六元函数实验 | 12/12、6/12、0/12 | 同一批种子，每次最多 64 对图，18 次弃权全部记录 |
| 双图选择题生成 | 12/12 | 只说明满足构造约束 |
| 独立排序后观测分区数 | 12/36 | 相同集合划分会折叠 |
| 逐次排除已用分区后 | 36/36 | 仅约束该批次，不代表 36 类创造机制 |

分区比较把每个观测按首次出现重新编号，忽略两条条件的顺序，并对 k 与 −k 的读序取较小编码，保留目标分区和选中输入。输出改名、非零倍乘或平移通常会被合并。语义、连续域上的一般重参数化和完整证明链不在此判据内。它既可能合并不同教育意图，也可能漏掉等价结构。组合对照只用于实验，网页没有跨会话历史。正式原创准入仍为 0/60，历史 617 题未完成全结构对齐，不能因低重复就准入。

实际失败包括二次式的中点斜率恰等于割线斜率，错误算法也能彼此等价。另一项遗漏幂次系数的尝试又等于从零起算的割线斜率。候选被去重拒绝，保留五项数值互异的门禁。早期 Typst 试排曾把相邻变量读为一个标识符，集合出现多余括号，条件分隔符输出字母，三条件附题溢出一页。已修复并重看。普通预检没有检出所有数学符号问题，需要保留视觉检查。

## 语料与教学信号

CC1 使用 ATHENA 的 cc1-d7190edc0269-40731c7fc171，36 份，28,840,670 字节。按 2021 年及以前和之后分开，提取 400 和 407 个带分小问片段。作者侧统计同一小问内的概念组合。函数值与积分 19/18，函数值与斜率 18/35，斜率与积分 1/6。词表中的 value、normal 等有歧义。更严格的逆向计数线索要求存在值或范围词，并在解、根、交点等词附近有明确基数。两段仅匹配 2 和 3 次，未把它们自动升级为数学定律。实验支持研究多条件逆推，但尚未证明从学生卷自动学会证明、区分度或评分目的。

原始共现加权把 12 次自由选择中的 11 次推向求斜率，未加权时仅 4 次。采用弱权重和现有导数负担惩罚后，3 次求斜率、9 次求积分。与相同负担下关闭学习相比，2/12 个计划改变。指定最终目标时为 0/36，因为其余两类观测已经固定。仍有偏向积分的问题。这一负结果限制了关于学习的主张。程序使用预先冻结的聚合数，运行教师工作台无需语料入口。

## 整卷与产品

教师校样台 /methods#olympus 支持 2026、2027，第一卷的最终目标、附题条件数与随机种子。浏览器实测默认 17 与 5 号斜率目标、两条件的切换，第二卷 SHA 前缀分别为 9aaf0b7e07b2、1cebaef7e312。切回原综合题也返回学生和教师文件。网页在本机运行，默认端口 8765 的旧会话无需停止，本轮在 8766。三条件可能无解，请保留弃权。教师环境可看到答案，不能直接当作独立验证端。

| 成分 | 题位 | 分值 |
|---|---|---|
| XIV 参数反推、平均值干扰项、双图条件概率 | 第一卷 5、A7、A20 | 8 |
| XIII 运动搜索重跑 | B3 | 12 |
| 人工六问框架，软件搜索分组反转 | B2 | 13 |
| 既有材料 | 28 | 87 |

合计 33 题 120 分。按生成来源，4 个程序构造题位 20 分、1 个半自动题位 13 分。按本轮新增机制只有 3 个题位。运动领域在这批程序构造题中由三题降到一题。保留长运动题的位置，把多项式反推放在无技术卷；考虑 A4 和 A9 已有导数、A14 已有积分，选择另一次数的多项式作早段诊断。A7 对照积分总量、中点值、两端均值、平均变化率。A20 的两条复合路径增加读图与条件化负担。仍有同类能力重复，现有局部负担计数使 A7 在当前布局中总是选平均值。原有的题数、考试时间、分数框架仍由人确定，未实现全局自由排卷或实测完成时间。没有专业教师确认难度、学生效果和商业适用性。

沿用 [VCAA 技术说明](https://www.vcaa.vic.edu.au/assessment/vce/approved-technology) 与 [Methods 考试资料](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods) 对应的研究配置。第一卷无技术，2027 第二卷按限制模式写明技术要求。未在实机或正式考场验证。公式页为自编节选。

本机 output/pdf/olympus-press 包含 student、teacher、editable、review.json、author.json。附题 5 分，两页。output/pdf/olympus-closure 包含新定义调查题，另两页。首轮对照及最终组合去重分别在 olympus-release 与 olympus-check-0b61999c-b3b1-4ebd-beb3-dd7f571a4e94 下保留。首轮目录仅用于追溯。两次最终整卷 review.json 的 SHA-256 均为 e074dbb2eddb1bd93e8e132bd2216985c18d272cfe24076e0892c4b7fdc07835。

对完整 40 页与十三轮 level 校样逐页比较，32 页灰度摘要相同。变化页为第一卷 6、第二卷 4/8/13、第一卷评分 3、第二卷评分 1/2/5。运行 A4、字体嵌入、字形可见性、分值、题号、页脚与分页检查，另用 Poppler 查看变化页面及两份附题。图标与题干之间增加间距。尚未实体打印。局部复算不覆盖全卷。

## CONVERGENCE 联调与交接

ATHENA 起点 12fecfda79e01199320c5f7c9301b9f7b57520bc，代码 12657e38d8831b123855f0342bca624a7aabbf00 已推送核验。TITAN b1e98fe59432bd58dba5eeb45d33742c68f44d91，NEXUS 44367ad1d3711cd0e164f1b3ff8f007f0184808e，远端未变。合成试卷走既有 ID1 导入通路。学生卷 SHA-256 如下。

- 第一卷 9a4f249f1f9b8e898bb7f55e4f5d48463682df1dde5a865675eb0441b76478b6
- 第二卷 9aaf0b7e07b216b4c01dbd25a954c4430ddf94663b6ed4e40ca5990a3e29bfe9

实际取回 33/33、分值 40+80，46 个小问分值。190 个公式出现位置中 185 个语义解析，5 个弃权。上轮为 177/181，分母已改变。仍无可靠的整题证明。合成故障重放产生 3 次更正、2 次撤销，5 次均应用，受影响依赖失效。全部 33 份记录未获正式来源认证，可检索与准入均为零。

| 接收方 | 需要的工作与验收证据 |
|---|---|
| TITAN | 检查第一卷 p8 Q7#3 分段只剩首项，第二卷 p7 A16#0 根式分母脱离主体，p11 B2#2 变量 q 与后续 B 连写。需要公式区域、字形证据、歧义状态及更正事件，维持正式排版 |
| NEXUS | p6 A13#0 区间定义域和函数箭头、p8 A20#4 两个复合不等式之间的条件竖线。后者 TITAN 提取完整且可渲染，当前语义仍弃权。需要条件事件与两图实体绑定，并交付匿名学生材料独立整题接口 |
| 保管方 | 继续 ORACLE-XI-CC2-request.json。核验来源、权利、家族近重复、混合页、答案隔离、签名、到期和撤销。CC2 仍无签发，新增 0。不得直接放开训练目录 |
| 协调方 | 独立进程断开检索，去标识学生可见材料，冻结求解输出再对照教师侧。正式独立整题 0/10，BLOCKED。上述本地回读与桥接均不计入 |

没有向外部发送试卷或代其他团队修改核心。未改 Split v4、封存资产或 main。未使用付费 API 和新模型。一次整卷加内部组合对照运行墙钟 5.44 秒、进程 CPU 5.64 秒，八份 PDF 共 694456 字节。最终回归 96 项通过，约 76 秒。内存峰值未采集。

核对 [Typst Python 0.14.2](https://pypi.org/project/typst/0.14.2/) Apache-2.0，嵌入 [Libertinus](https://github.com/alerque/libertinus) Regular/Bold 的 OFL 1.1 及 [New Computer Modern](https://ctan.org/pkg/newcomputermodern) Math Book 字面。后者按具体版本保留 XII 的 GUST 核查，不能将同包所有字体视为同许可。沿用本地 Edge、Playwright、pdfjs-dist 3.11.174、KaTeX 0.16.11 离线探针及 XII 软件清单。 [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html) 本机绑定报告 2.2、AGPL 或商业双许可。部署前仍需确认版本来源与 PyMuPDF、Poppler 及浏览器分发条件。商业放行未获确认。

## 复现和回滚

本机可从任意目录运行 pie/tools/olympus_studio.cmd，在终端保持打开期间访问 http://127.0.0.1:8766/methods#olympus 。它使用下列既有依赖，不安装后台服务。端口已被工作台占用时无需重复启动。新定义调查题清单 SHA-256 为 395960b3a7390bcb57e4b8af449610cc3c24291b0418688d0deb64f6adeb4c5b。按照下列修订后的命令重建，两份清单均与审校版相同。

使用前一轮固定的本机环境。只向新路径写入。已审目录存在时直接核验联调。首次重建可在空缺时把重建路径指定为 output/pdf/olympus-press。桥接只接受两份固定哈希。独立环境不得执行语料学习。以下均为内部开发步骤。

```powershell
$mie='D:/workshop/vce-math-intelligence'
$py="$mie/engine/.venv/Scripts/python.exe"
$runtime="$env:TEMP/athena-oracle-ii-runtime"
$pub="$env:LOCALAPPDATA/athena-publishing-1"
$env:PYTHONPATH="$PWD/pie/src;$runtime;$pub"
$env:PYTHONUTF8=1

$run = "output/pdf/olympus-$([guid]::NewGuid())"
$closure = "output/pdf/olympus-closure-$([guid]::NewGuid())"
& $py -B pie/tools/olympus_run.py $run --experiment
if ($LASTEXITCODE) { throw 'book failed' }
& $py -B pie/tools/olympus_define.py $closure '[[2,4,6,1,3,5,7],[3,3,6,6,1,1,4],[1,2,3,1,2,3,2]]' --conditions 3 --multiplicity 4
if ($LASTEXITCODE) { throw 'transfer failed' }
Get-FileHash "$run/review.json","$closure/review.json" | Format-List Path,Hash
& $py -I -B pie/tools/verify.py $mie -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
$deps="$env:LOCALAPPDATA/athena-titan-v1";$env:NODE_PATH="$deps/node_modules;$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules";$banks="$deps/olympus-$([guid]::NewGuid())"
Write-Output $banks
node pie/tools/titan_roundtrip.cjs $banks olympus
if($LASTEXITCODE){throw 'bridge failed'}
& $py -I -B pie/tools/verify.py $mie tools/convergence.py $banks olympus
& $py -B pie/tools/studio.py --port 8766
```

仅在获准作者研究进程中按 AGENTS.md 先读中央契约，核对 ATHENA status 返回的 JSON、角色与 CC1 版本，再执行下列只读统计。授权校验失败立即停止。

```powershell
& $py -I -B -c "import sys;sys.path.extend([r'$PWD/pie/src',r'$runtime',r'$pub',r'$PWD/pie/tools']);from olympus_study import fit;print(fit())"
```

回退可用原 /methods#design 入口或单独检出 12fecfd 运行旧软件。保留全部本地校样，禁止重置共享分支、删除资产或强推。
