# ORACLE XIII · ARCHITECT

2026-12-13 · ATHENA · DEVELOPMENT · Production HOLD

## 先验证软件做了什么

本地启动 [按目标设计](http://127.0.0.1:8765/methods#design)。默认任务要求折返两次、条件概率、反推传感器位置、五问十二分。可改变目标、分值、折返数、是否给图、额外约束和年份。搜索不到时清空旧下载并给出失败。入口接受结构化需求。没有任意自然语言理解或外部模型调用。

实际交付位于工作树 `output/pdf/architect-release/`。使用 joint/student/student.pdf 和 counterfactual/student/student.pdf 做最小对照。两份学生材料的操作目标相同，第一张速度图的初速度为 2，第二张为 3，其余节点相同。由程序搜索得到以下结果。

| 学生需要区分的量 | 原图 | 单点干预 |
|---|---|---|
| 正向运动中的条件时间概率 | 1/3 | 1/3 |
| 路程 | 7/2 m | 4 m |
| 记录三次事件的传感器位置 | 0 < h < 1 | 1/2 < h < 3/2 |

变化影响面积和事件计数的临界位置，同时保持时间测度不变。软件在精确有理数上求累计位置，枚举不同临界高度及相邻开区间，逐段计数，共用端点仅算一次。选择唯一可表述的目标区间，并查找可见变化能改变答案的第二个世界。由此检验学生能否区分速度大小和运动持续时间。该对照是同题干预，不增加原创数量。

## 创造边界

- 开发者写了世界表示、离散搜索域、教学动作、评分规则、英文短句和排序偏好。软件组合这些部件，不储存按请求逐条编写的完整运动题。它搜索带重根的因式乘积与整数折线，发现静止但不折返、重访、极值并列、正负位移抵消等关系，按前置条件及分值求解可行小问顺序。不是通用开放数学世界生成器。
- 运动任务中的数学参数、停顿与换向、图形、事件次数、分值组合和给分数据由运行时确定。多项式限一至三次，折线限 4–6 个单位区间，零点必须在节点。试题目标和英文表达的范围由程序限定。A 区新能力仅限距离题，干扰项来自有向变化误用、只考虑一侧、遗漏或重复一段等，按分数严格去重。
- 概率模块搜索分层概率和混合权重，寻找分层均胜却总体反转或平局，并反推权重阈值。level 版的分层优势分别为 0.2 和 0.3，汇总却为 0.58 对 0.65，局部配送比例超过 3/8 才能反超。offset 版两组平均均为 0.65，在相同权重下优势恒为 0.2。快递情景与六问框架由开发者设计。软件发现参数和关系，选择结论及相应推理分支。
- level 与 offset 各含两卷、两本评分稿、公式选页与答题卡。每套共 33 个题位。第一卷第 5 题、第二卷 A20、B3 为运动合成，B2 为半自动概率设计。共覆盖 32/120 分。其余 29 个位置来自 VIRTUOSO，含既有可变二次函数题。两套不能算两次从零生成考试。位置调度器在三个运动题位间搜索目标组合，以不同折返次数、操作覆盖和负担为条件。原有内容覆盖、书写时间、总分继续固定。运动题偏多，尚未获得真实完成时长、能力区分或难度标定。
- 两种考试配置参考 [VCAA Methods](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)、[2027 设备要求](https://www.vcaa.vic.edu.au/assessment/vce/approved-technology) 和 [学校通知 52](https://vcaa.vic.edu.au/administration/school-administration/notices-schools/2026/notice-schools-52-28-may-2026)。第一卷无技术，第二卷 2026 可用批准的 CAS，2027 采用限制模式，不要求用户自定义函数。其他年份拒绝。沿用 40 分、20+60 分练习配置，自编公式页未宣称为完整官方表。尚无 2027 实机或全课程符合性认证。

## 科学实验与失败

内部开发网格由 pie/tools/architect_run.py 的 challenge 生成。36 个组合加 4 个边界请求，使用相同数学域和硬约束。题型与评价协议均由开发者知晓，不能与外部盲测或历史 120 条挑战混算。

| 考型 | 请求 | 只检查首个满足折返数的世界，结构可行 | 约束搜索并通过印张预检 |
|---|---:|---:|---:|
| Exam 1 | 12 | 8 | 11 |
| Exam 2 A | 6 | 5 | 6 |
| Exam 2 B | 22 | 7 | 17 |
| 合计 | 40 | 20 | 34 |

基线允许与搜索版相同的小问规划器，但只检查一个数学世界。搜索版在印刷前同样有 34 个结构可行，故结构可行性对比为 20 与 34。另以首个可行方案为对照，27 个排序后得到更高的内部目标分。该分数直接参与选择，不能证明教师更偏好。首轮 27 份通过、7 份分页失败、6 份弃权。三问图题改为按图高和小问数分配续页后，34 份通过，6 份仍弃权。失败原始记录 output/pdf/architect/trials.json，复测记录 output/pdf/architect-release/trials.json。不存在数学正确率 85% 的结论。

四个单次折返的区间反推需求不符合当前唯一开区间筛选。三次折返、无技术、要求重新配平的一例超出本域负担或路径限制。另一个请求要求总位移为零后再做非平凡速度配平，唯一系数为 1，系统拒绝。程序能跳过无效候选并换世界。未实现任意条件的自动修复。分段图、坐标、聚合权重、分值和版式都有边界。

## 学习、相似性与分母

CC1 仅用 ATHENA。版本 cc1-d7190edc0269-40731c7fc171，核验 36 份、28,840,670 字节。按 2021 年及以前学习四类意图的相邻转移，在之后的 Dev 上测下一意图的平均负对数似然。第一卷 90 对由 0.91281 降至 0.88837，第二卷 220 对由 0.95458 降至 0.94270。分界来自抽取小问的起始标志和跨页距离，可能跨题误连。课堂动作分类依赖启发式词法。损失变化有限。重新拟合与程序内匿名汇总相符。关掉转移分值后 34 个可行请求中 15 个更改了实际小问顺序或组合。未证明学生学习收益。

合成域内有 98 个乘积实例、14284 个折线实例。归并数值缩放、整体反向后，以累计高度顺序、并列、重根以及表示形式得到 24 与 117 个粗结构类。实际 34 个印张命中 24 个粗结构类、34 个结构和任务顺序联合键。这些键可能混合等价设计，也可能拆开同类题，不能视为原创题数。

architect_overlap.py 对两套的 8 个变更位置，比较 2504 个相邻 Dev 小问窗口。6 个位置有至少三项共同线索，与完整线索集合相同的有 0 个，最大英文五词组覆盖约 1.41%。这是粗粒度筛查，删去了数字及大量数学符号，历史图形、完整约束与推理链未逐一比对。这个结果也不能替代 617 题的结构复核。正式研究准入仍为 0/60。CC2 沿用 ORACLE-XI-CC2-request.json，等待保管方逐对象核权、家族和答案隔离、版本签发与撤销水位。没有新签发，未访问其他角色或封存数据。

## 印张与数学证据

保留 Typst 0.14.2 与上轮字体，扩展矢量折线。保留嵌入字体、墨迹、题号、评分行和页脚冲突检查。新视觉读取器只接收学生 PDF，按最终图中的轴、刻度与标点量测，检查折线采样的灰度墨迹，再以中点速度累加。它能复核这类图的坐标与位移，无法证明任意题目的语义正确。作者侧 SymPy 独立积分检查 98 个多项式，另在折线子样本按四分点复算和半开区间计数。没有将作者数据交给独立求解器。

两套共 80 页均渲染。各有 28 页的 Poppler 灰度结果与上一轮已审版完全相同。逐套查看其余 12 页拼版，包含第一卷 1、6 页，第二卷 1、8、11–14 页，两本教师稿分别第 3 页和第 2、4、5 页。另审 joint 与 counterfactual 各 3 页。初稿发现负上界紧邻小于号被排为箭头、折线与刻度文字相碰、相邻评分点重复奖励同一证据，均回修。最终每页摘要见各目录 review.json，灰度图在 proof。教师入口默认下载的学生及教师单题哈希和整卷第二卷哈希均与交付一致。已实测冲突后拒绝与 390 像素视口。无实体打印、教师盲评或一般视觉忠实度证明。

## CONVERGENCE 与任务交接

ATHENA 起点 f04160587b72b8bb38183ea1bb08c55371b20532，新软件 f7f17c5d8814dea62dcf4f4a0dacdbd29cbbb507，已推送并核验。TITAN 从 8728113 迁移到 b1e98fe59432bd58dba5eeb45d33742c68f44d91 的 ID1 版本，NEXUS 固定在 44367ad1d3711cd0e164f1b3ff8f007f0184808e。保留 XII 旧路径及哈希白名单。未合并其他分支。

- 实际输入为 level 版两份学生 PDF。TITAN 恢复 8+25 题、40+80 分及 46 个书面小问分值。仅这一套进行正式代码路径兼容实验。新版本的同号题身份修复未经本卷重复编号样本验证。
- question-record/v1 minor 2 导出 181 处，NEXUS 解析 177 处，四处弃权。上轮的 182/185 使用不同印张，不作准确率增减比较。所有记录标为合成、归档，0 可检索。故障快照重放 3 次更正、2 次撤回，SQLite 回读确认失效。没有测活跃分布式缓存或真实跨版本撤销。
- A-T2 交 TITAN。保留 10 pt 分值上标与 12 pt 回归对照。请核对第一卷第 7 题的分段归属、第二卷 A16 嵌套分数与根式、B2 的表格和正文边界。新增问题是参数 q 后的句号和下一句 B 被合成同一数学表达。
- A-N2 交 NEXUS。请核对 A13 含区间映射的函数定义，B2 遇到边界冲突应保持弃权。仍需只接收匿名可见页的整题求解接口，先冻结答案、定义域、单位、推理和不确定性，随后由协调者比较。29 张学生可见页面已备于 level/visible。禁止给求解方传入教师稿、设计、源稿、种子或历史检索。正式独立整题 0/10 BLOCKED。以上为仓库任务记录，未代替对方签收。
- 使用既有硬件、现有字体与研究依赖，未引入新商业运行库。PyMuPDF、Poppler 等再分发边界仍遵循 XII 报告。付费 API 零，未上传受保护内容，未修改上游核心、冻结资产和 Split v4。工程回归 91 项通过。

## 复现与回滚

在 ATHENA 工作树根目录使用 XII 报告中已有 Python、Typst、Playwright、Edge 和本地依赖。所有输出目录须为新的空缺路径。全套重建用新目录，TITAN 桥只读固定已审版及其 SHA。初次部署且尚无已审目录时，可将重建目的地设为 output/pdf/architect-release。

```powershell
$mie = 'D:/workshop/vce-math-intelligence'
$py = "$mie/engine/.venv/Scripts/python.exe"
$runtime = "$env:TEMP/athena-oracle-ii-runtime"
$pub = "$env:LOCALAPPDATA/athena-publishing-1"
$env:PYTHONPATH = "$PWD/pie/src;$runtime;$pub"
$env:PYTHONUTF8 = 1
& $py -B pie/tools/architect_run.py "output/pdf/architect-$([guid]::NewGuid())" --year 2027
& $py -I -B pie/tools/verify.py $mie -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
$deps = "$env:LOCALAPPDATA/athena-titan-v1"
$env:NODE_PATH = "$deps/node_modules;$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
$banks = "$deps/architect-$([guid]::NewGuid())"
node pie/tools/titan_roundtrip.cjs $banks architect
if ($LASTEXITCODE) { throw 'TITAN failed' }
& $py -I -B pie/tools/verify.py $mie tools/convergence.py $banks architect
# 如本地 8765 尚未启动
& $py -B pie/tools/studio.py
```

仅在 CC1 授权研究阶段，先按 AGENTS.md 阅读中央契约并核验版本和 ATHENA 角色，再分别运行 pie/tools/architect_study.py 和 pie/tools/architect_overlap.py。两者强制经过 authorised()。独立评估环境禁止执行这两项。旧校样台仍在 /methods，可回到 f041605 独立运行原出版流程。所有校样保留，禁止强推或覆盖历史材料。
