# ATHENA · ORACLE XVI 续研 · 从评分分歧到教学追问

2026-12-15 · DEVELOPMENT · Production HOLD

## 从首轮观察到可检验的教学设计

[首轮 33 题逐项证据](CONVERGENCE_FIRST_CROSS_ENGINE_INDEPENDENT_GRADING.md)永久用于开发回归。6 道完整正确、1 部分正确、1 错误或无效、25 弃权，7/120。冻结预测及副本、评分文件、两份历史教师稿的 SHA-256 与启动时相同。没有重新求解或复标。下表的观察来自引擎表现，没有学生样本，不能推断真实学生误解的频率。

|观察|可检验假设|本轮处置|
|---|---|---|
|A6 正确值与题给量相同|单次命中不能鉴别方法|先令两种算法同值，再只改变一个权重。要求预测、计算和解释|
|I1(a) 终式正确而方法证据不足|准确分是否依赖过程会改变裁决|保持方法分独立，教师可对仅有正确数字的示例裁决。交换两种有效方法应同分|
|B2(d) 用标签代替评价|结论分和论证分混在一起会高估解释质量|正确判断和充分理由分别标注。单独标签不支持任一分|
|B4(d) 后续条件可能错绑|跨页时丢失或提前披露条件会改变任务|续页重印函数定义，新增分布条件只在后问给出。篡改续页函数的反例被拒绝|
|I3 作图区与必需图含义不同|遗漏必需图会使输入不充分|两幅离散函数图承载 12 个函数值。回读轴、刻度和点，缺图拒绝。正式协议另列 workspace|
|A16、A19 近似与舍入假设|隐含约定可能使阅卷人意见不同|新题明确独立重复、等概率抽样和精确值。近似场景的教师一致性尚未测定|

**可重复的数学干预。** 设两组的率为 a、b，权重为 n、m。合并率与简单平均之差为 (n−m)(a−b)/(2(n+m))。先令 m=n，再保持 a、b、n 不变且选 m≠n、a≠b，第二问必然区分两种算法。各域枚举 1600 组小整数，限制合并率的最简分母不超过 10。流量题从 6 变到 20/3 升每分钟，独立枚举各分钟供水量可复算。抽样题从 7/20 变到 1/3，逐名枚举与总人数加权相符。两种情境共享同一数学关系，无法证明已发现不同领域的新教学理论。

## 规则归纳与竞争实验

教师工作台要求两个决定，分别针对无过程的正确数值和无理由的明确正确判断。每种设置有 17 种人工校准状态，其中两项由输入裁定，部分格子未知。六个布尔证据为正确数值、有效过程、等价过程、正确判断、充分理由、裸标签。四行按准确、方法、结论、理由分别学习。每行最多两个充分条件，每个条件由一或两项正证据构成。结论只允许依赖判断和理由。多解时请求最能划分候选的示例，矛盾时拒绝。穷举 64 种状态检查方法交换及标签无关性。仅允许已审核的英语表达落版，未执行自动产生的代码。

|数值独立 / 判断独立|留出状态|归纳分歧|汉明最近示例分歧|各行独立分歧|直接明文规则分歧|
|---|---:|---:|---:|---:|---:|
|否 / 否|47|0|17|18|0|
|否 / 是|47|0|27|6|0|
|是 / 否|47|0|18|14|0|
|是 / 是|47|0|28|0|0|
|合计|188|0|90|38|0|

每个设置只要有一行与人工真值函数不一致就记该状态一次。最近示例按行忽略未知值，距离相同时取较小编码。完整分歧编码见本地 study.json。四次复用相同 47 个留出状态。这里的 188 次比较没有独立抽样意义。明确规则和归纳并列，足以否定此实验中归纳优于直接配置的说法。支持的进展是示例能改变同一输入下比较题 b、c 的学生指令和教师给分条件，并能拒绝含混示范。不能自动判读任意学生答案，未获真实教师校准，也未超出预设条件空间。

## 空白卷与出版

参照 [VCAA Mathematical Methods 考试规范入口](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods) 的第一卷计时与分值。没有导入现成卷页。先预留 5 分，枚举 19 种预算组合，再构造数学参数并检查页面。旧模块提供图、参数约束、运动及密度构造，授权 Dev 规则参与三角微积分。情境、语法和目标排序仍由研发方定义。CC1 此次仅 36 个可用对象，未从受限评分稿获取教师行为。

|版本及工作台选择|按题序的分值|页数|
|---|---|---|
|流量 7，给数值独立分，不给判断独立分|4、5、5、6、6、6、8|学生 9，教师 7|
|人数 16，不给数值独立分，给判断独立分|4、4、5、6、6、7、8|学生 9，教师 7|

初稿 7 和 15 共享密度题与运动条件，保留于本机 written-press，不作为交付卷。现按版本切换运动约束组合，批量生成时检查规范空白后的题干源码摘要，最终 14 个摘要不同。运动题分别出现穿越起点和恰在静止时回到起点，后者不能只数严格变号。两题仍属近邻。源码摘要检查仅覆盖本批，未完成历史结构排重。两卷各自为 40 分第一卷练习，第二卷的 20 道选择及 60 分书面题尚未由此规划器构造，不能合计为完整考试。整卷难度、时间、答题空间和课程代表性待教师试用。没有新增研究或生产准入。

学生 PDF 解析函数单独读取学生字节，调用方再将读数与构造记录比对。逐点回读图，按打印文字枚举流量或人数，数值积分复核归一化和尾概率，核对续页定义与各题分值。另查教师稿每卷 40 个单分项。32 页均做灰度版面预检和缩览，未做实体打印。没有对全部题目完成第三方独解。第一次热更新后浏览器第二套与命令行不一致，重启本地服务后两次 HTTP 200，四份 PDF 均逐字节一致。更新后必须重启已有服务才能验证对应版本。

|PDF|SHA-256|
|---|---|
|rates student|7850be6398bf8e265ee6c052bb74e32d3837ffa989ee3cbe9c2ffbb51cb840fe|
|rates teacher|38f7497fe175b2411b76adc5c6cffb0b07d9627a6b0d33711ae3e8bf420d9041|
|proportions student|c34f058d201d56e0d192ef4a349fad689f7f1e71622bbea2b48e60365e8e5be6|
|proportions teacher|6c3846337f6639370d64d31b99ac707cdddae94fd4f920e765e4c36fef2ac822|

[正式十题交接提案](../../handoff/ATHENA_CONVERGENCE_TEN_PREFLIGHT.md)仍为 0/10 BLOCKED。未调用通用求解器重测、修改另两引擎或向其传递评分信息。付费调用 0。本轮两套生成总墙钟 11.26 秒，进程 CPU 9.97 秒，不含浏览器、额外缩览与回归。未采集峰值内存。

## 本机复现

在项目根目录 PowerShell 运行。仅授权作者环境可出版，勿在独立求解环境运行。需本机原有 Python 3.13、出版依赖与网关。输出目录必须不存在。

```powershell
$result=D:/workshop/vce-corpus.cmd ATHENA status;if($LASTEXITCODE){throw 'CC1'};$s=$result|ConvertFrom-Json -ErrorAction Stop;if($s.role -cne 'ATHENA' -or $s.version -cne 'cc1-d7190edc0269-40731c7fc171' -or $s.available -ne 36){throw 'mismatch'};$result;
$py='D:/workshop/vce-math-intelligence/engine/.venv/Scripts/python.exe';$pub="$env:LOCALAPPDATA/athena-publishing-1";$runtime="$env:TEMP/athena-oracle-ii-runtime";$env:PYTHONPATH="$PWD/pie/src;$runtime;$pub";$env:PYTHONUTF8=1;
& $py -I -B -c "import sys;sys.path.extend([r'$PWD/pie/src',r'$runtime',r'$pub',r'$PWD/pie/tools']);from written_study import main;main()" output/pdf/written-replay
if ($LASTEXITCODE) { throw 'publication failed' }
& $py -I -B pie/tools/verify.py 'D:/workshop/vce-math-intelligence' -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
if ($LASTEXITCODE) { throw 'regression failed' }
.\pie\tools\written_studio.cmd
```

打开 http://127.0.0.1:8769/methods#written 。完整回归使用 verify.py 锁定的历史 MIE 44367ad1，最终 114 项通过，97.18 秒，仅为兼容性测试。正式发布候选需另做原生隔离验证。回滚时停止本轮工作台，在干净分支审核后用 git revert 对本次单独提交创建逆向提交，保留本地成品和冻结记录。基点 cedd46ecc73d0d4b8b1b973a93e67ac3ba25622b。
