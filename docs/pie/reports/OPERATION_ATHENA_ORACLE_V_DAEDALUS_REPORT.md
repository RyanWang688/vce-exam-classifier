# OPERATION ATHENA · ORACLE V · DAEDALUS

2026-12-12 · **PARTIAL · DEVELOPMENT · Production HOLD**。新增付费调用 0。未启动封存评价。本文记录阶段交付，研究级准入 0/60，生产准入 0。

## 现场与版本

起点本地和 GitHub 同为 778bee9017cee01ea568b74d36e70e7fa26f0387，ATHENA 工作树干净。未发现未提交的 V 代码或正式报告。已接续 IV 的 39 道深读、38 道视觉判定、35 份字段记录和 11 份全部可判定记录。原先 30 条未见请求首轮为 13 通过、16 弃权、1 失败，保留为已揭示回归资料，本轮没有重新计分。

- TITAN main 实查 0ebc20ac3734b7dda89c8eae83fe654f05be6847。[ATLAS 报告](https://github.com/RyanWang688/vce-exam-classifier/blob/0ebc20ac3734b7dda89c8eae83fe654f05be6847/docs/eval/OPERATION_TITAN_P2_ATLAS_REPORT.md) 已到 Base 106，61 题定向集报告由 Base 104 的 20 提至 36，635 份输入哈希一致，仍缺 4 个测试文件。L3 仍是影子结构。该统计沿用上游判定。本站没有重跑 635 份或读取逐题 Validation。历史重建账本不等同原件。
- NEXUS 44367ad1d3711cd0e164f1b3ff8f007f0184808e。[Phase V-A](https://github.com/RyanWang688/vce-exam-classifier/blob/44367ad1d3711cd0e164f1b3ff8f007f0184808e/docs/reports/PHASE5A_INTELLIGENCE_BREAKTHROUGH_REPORT.md) 有公式 IR、检索和 Contract v1.2 事件能力。本轮调用其冻结源码的 parse_to_canonical_ir。未找到已发布的无答案整题验证入口。
- 本轮只写 feature/pedagogical-intelligence-engine。未合并 main，未更改 TITAN 或 NEXUS。7aae252 冻结内部需求与 P7，2067f79 首跑规划器，99e4073 教师界面和应用模型，bde7445 校准与重试，d53ef5b 最终研究证据和排版。各检查点已测试、推送并以 ls-remote 核对。PDF、原卷及私有逐题数据不进 Git。

## P1 · 原件与机制

本地 base74 原始提取目录已不在原路径。保留原读取器的提交门禁，新建独立 Atlas106 路径，核对 Split v4、运行摘要哈希、解析器 10e42b3、每份 Dev 题库身份及核读原卷 SHA。新增 21 道按原队列顺序选取，不替换缺失原件。旧自动字段保留版本，新核读标明独立提取版本，不用混合数据测解析器改进率。

|量|778bee9|本轮后|分母|
|---|---:|---:|---:|
|逐题机制|39|60|150|
|视觉队列角色|38|42|100|
|七字段有记录|35|56|100|
|七字段无 UNKNOWN，包含识别失败|11|32|100|
|独立教师机制复核|0|0|150|

按 Exam 1、2A、2B 深读 17/42、27/84、16/24，视觉 15/23、10/42、17/35。新增 147 格中 74 一致、26 不一致、47 不适用。7 个图域重新投影到核验原件，人工目检，L08 有页边栏干扰。署名 Codex 内部研究判断。[字段与迁移](ORACLE-V-review.md) · [累计分母](ORACLE-V-review-metrics.json) · [给 Claude 的定位](ORACLE-II-titan-issues.md)。剩余 90 道深读、58 道视觉和 68 道完整字段判定仍待完成。新审 M12 原页有四个选项，本批按需求做五项，未认证现行版式。

机制索引按卷式查询。Exam 1 在 L03 的复合域审查后选择有定义的接触点，Section A 采用 K07 的连续到离散可行性以及 K09 的严格边界。Section B 按 J08 的顺序从期望、条件、样本、比较中取适合分值的节点，L08 对运行制度变化前的标定和累积次序作约束。部分索引只用作设计依据或守卫。没有把 60 项判定全部编译成可执行策略。

## P2–P5 · 可运行成品

本地 output/pdf/daedalus 下有 E1、A、B 三组成对学生稿与教师稿，分别 6、20、10 道，单题单页。B 有 4–6 小问。它们是选题研究册，不是按总时长组好的完整模拟考。重建无需历史语料。现有 Question、Prompt 和 Mark 表达目标、依赖和评分，Contact 和 Choice 另有轻量结构。自动组合按要求筛模型，按种子选可行结构，部分家族从目标反推参数。仍依赖显式数学构造规则，尚不能任意拼接知识点。

|试验范围|已运行的数学关系|主要边界|
|---|---|---|
|短答|多项式、指数、对数、有理函数、正弦周期、仿射复合、逆函数与切线|外层函数受限，梯度要求依赖局部可逆性|
|选择|绝对值变换、根式定义域、二次式参数与范围、链式求导、命题等价、条件概率、二项期望、整数优化、周期|每种操作都有预定义错误模型，认知来源为推断|
|长答|分段累积、参数反求、概率密度及混合、运动与位移、空间优化、重复试验、非线性校准、鲁棒整数决策|多题共享流量或校准结构，10 题不代表 10 个互异数学家族|

**B1 的五问 12 分**用图中终点确定时间 6、流量 24。首阶段积分为 48，观测总量反推出第二阶段斜率 −3/2。引入抽水后，净流量在局部时间 4 变号，实际时间为 10。对全程比较，最小容量 60 千升。另一条路径用泵速与流量之间的面积。分值 1、2、3、3、3。B5 改问溢出，B9 改问维持供给所需的初始储备，均需检查可行性。B6 从局部概率比反求成功率，再把重试次数设计成满足整批可靠性的最小整数。B10 从复合响应的最坏增益反推整数设定。

认知层级是研究估计。A1 低，识别平方下界是否可达。E1 第 1 题中，需要从图重建内层直线并转换为逆函数梯度。B10 高，须在所有可能增益下同时保证输出和定义域。独立教师难度校准 BLOCKED。评分清单按分列出，长题给出替代路径提示。教师稿配学生稿使用，部分替代路径未展开成第二份完整证明。

视觉路径包括非线性终点标定、直线两点求斜率、零点读参、绝对值图像选择、相交集合计数、扇形概率、相邻波峰周期、密度支撑与阴影、速度过零、相邻概率柱高、围栏几何与响应上界。部分路径仅靠图内标注也可解。未完成每个机制的去图反事实、一般多曲线交点或多图联合推理验收。学生版只用可见字形与矢量线条。回读模块不导入生成器，复算完才与教师值对照。它与生成器同团队、同数学范围，读图还依赖版式约定，不具备通用独立性。不能据此认证全部条件、证明、单位或替代解。

[打印检测](ORACLE-V-print.json) 对 72 页做 120 dpi Poppler 单色渲染，检查页数、页码、非空、重复和文字边界。抽查灰度页后移动了短答图中的端点标签。没有实物打印。20 道选择题做了五选项局部唯一性检查，包括有理数归约、符号展开、区间代表点和图像顶点。开发中交集为 4 时出现 4/12 与 10/30 碰撞，已拒收并更换错误机制，覆盖参数 3 到 8。没有把学生答错频率当作已知事实。

## P6–P7 · 准入及跨引擎

原 base74 签名缓存核验 SHA 后逐项对齐 base106，617/617 唯一题号可定位，继续排除 2 条歧义记录。[35 份旧稿和 36 份新稿](ORACLE-V-structure-expanded.json) 分开比较 21,595 和 22,212 对。历史规范化多项式 51，显式回指 7，图域 176，数学约束词 320，情景信号 252。词汇和框数不能替代拓扑或证明依赖。旧稿 E21 的两个候选里一个是平均变化率，一个仍为平均值。新 A13、A14 各有一个根式定义域候选。保留复核，不因公共机制判抄袭，也不因未匹配判原创。完整历史约束、解法、情景和图像拓扑仍缺。旧 35、新 36 均为 DEVELOPMENT，RESEARCH VERIFIED 0，PRODUCTION ELIGIBLE 0。没有自动晋级通道。外部教师未到位不阻断内部草案。未放行已知数学错误题，零准入不表明零错误。

[P7 实测](ORACLE-V-atlas.json) 消费 TITAN evidence-slice/v1 1.0.0，解析器 217f975，非 base106。官方检查器 6/6，全部为反复开发过的 Dev 记录。20 题包括 9 个带图记录、0 个表记录、125 个结构、166 个字形候选。10 题有冲突，9 题疑似静默丢失，分类可交叠。NEXUS 在 521 个不同输入去重后，761 个公式位置中 262 个返回 parse_ok，9 题的所有位置均可解析。这是解析标志，不能判断原页是否正确。16 题过不了机制学习筛查。按发布事件重建差异槽位，应用 53 次更正与 10 次撤销，结果与当前指纹一致。没有验证独立旧库或持续更新服务。

**接口请求**。Claude 请在下一版补带表样本、修订前快照与图域归属证据。Gemini 请冻结只接收学生 PDF 字节与内容摘要的整题接口，返回条件的可见定位、逐问独立答案、域限制、候选根排除、信息不足、替代证明与弃权原因。另需在求解结束后独立提交待判解法的接口，以及只读的结构比较接口。student-only 目录内仅 10 个单题 PDF，已回读且核对正文，不带生成参数、评分或 IR。未发给外部人员。整题 NEXUS 验证 0/10，BLOCKED。没有用本地结果模拟。

## P8–P9 · 教师操作与冻结请求

运行 studio.py 后访问 http://127.0.0.1:8765/ 。本机仅 Methods。Section B 可选自动组合，例如输入“分段函数、积分、现实情景、必要图像和参数求解，5个小问、12分”，表单设 5 问、12 分、带图。界面显示识别到的关键词，参数变动清空预览，重新生成并复算。Edge 已实测三种卷式、自动组合、修改参数、教师版下载。中文与英文有限关键词解析会遗漏自由文本细节。难度与卷式绑定，情景勾选为必要条件，未勾选允许模型自行使用情景。没有多课程、通用语义判分或外部服务。

|内部 120 条，每式 40|生成|Exam 1 本地相符|2A|2B|合计|弃权|失败|
|---|---:|---:|---:|---:|---:|---:|---:|
|[2067f79 首跑](ORACLE-V-results.json)|83|36|40|6|82/120|37|1|
|[应用模型回归](ORACLE-V-regression.json)|97|36|40|21|97/120|23|0|
|[校准回归](ORACLE-V-transfer.json)|112|36|40|36|112/120|8|0|
|[加入重试模型](ORACLE-V-development.json)|120|40|40|40|120/120|0|0|
|[最终排版重放](ORACLE-V-final-replay.json)|120|40|40|40|120/120|0|0|

原始 [120 条内部需求](ORACLE-V-internal.json) 在 7aae252 冻结，按每式 10 主题、每主题 4 组预算及图像设置产生，作者可见，不是独立保管。首跑本地相符 68.3%，2B 15%。89 号四问带图稿超页，已调整答题留白。最终 120 份栅格哈希不同，题面卷式、分数、问数、图像开关对上 120 份。数学层仅为有界本地复算相符，教学意图未独立审查，原创性 BLOCKED，外部盲测 NOT RUN。不能报告全请求有效通过率已达 85% 或各式达 80%。原 30 条的 43.3% 和 2A 的 20% 不同分母，不能与新结果直接算提升。

## P10 · 复现

Windows，PowerShell 7，仓库根目录。实测 Python 3.13.18、SymPy 1.14.0、PyMuPDF 2.2、Windows Cambria、Poppler。以下用本地已缓存依赖，其他机器替换等价路径。严格回归 41/41，测试数不代表命题能力。

~~~powershell
$mie = 'D:/workshop/vce-math-intelligence'
$py = "$mie/engine/.venv/Scripts/python.exe"
$env:PYTHONPATH = "$PWD/pie/src;$env:TEMP/athena-oracle-ii-runtime"
$env:PYTHONUTF8 = 1
& $py -I -B pie/tools/verify.py $mie -c "import sys,unittest;sys.path.append(r'$env:TEMP/athena-oracle-ii-runtime');r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
& $py -B pie/tools/daedalus_run.py output/pdf/daedalus
& $py -B pie/tools/print_v.py output/pdf/daedalus
& $py -B pie/tools/daedalus_run.py challenge
& $py -B pie/tools/studio.py
~~~

只在具备对应授权和哈希匹配的本机执行以下来源研究。缺一项即保留缺失，不允许换源。review_v 重建既有研究判断的私有定位，不自动新增人工核读。

~~~powershell
$bank = 'D:/workshop/vce-bank'
$slice = "$bank/contract/p7-slice-2026-12-11/evidence-slice-v1.0.0.jsonl"
& $py -I -B pie/tools/verify.py $mie tools/atlas_dev.py $slice
$cache = (Get-ChildItem "$env:TEMP/athena-oracle-iv/structure/998a*.json").FullName
& $py -B pie/tools/structure_v.py "$bank/base106" $cache "$env:TEMP/athena-v-index"
$snapshot = (Get-ChildItem "$env:TEMP/athena-oracle-iii/grammar/*0f85*").FullName
& $py -B pie/tools/review_v.py $snapshot "$bank/base106" D:/workshop/vce-exam-classifier/tmp-fixtures "$env:TEMP/athena-v-reviewed"
~~~
