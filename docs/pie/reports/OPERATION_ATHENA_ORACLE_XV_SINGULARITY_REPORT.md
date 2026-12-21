# ORACLE XV · SINGULARITY

2026-12-13 · ATHENA · Mathematical Methods 专题测验 · DEVELOPMENT · Production HOLD

## 结论与研究范围

本轮做到了两件不同的事。给出有限组输入输出，程序可以归纳关于两个数值和两个变化量的运算。在指定候选空间内，程序可以从希望得到的变化反求产生这种变化的表达式。后一个问题在连续微积分和离散计分上共用同一段代码。两者进入了实际学生卷和教师稿。

当前不能自动读完陌生课程后获得通用命题能力。研究者给出了运算的假设空间、搜索目标、教学动作、英语、评分分解、题目长度选择、专题预算与审校条件。运行时决定运算系数、表达式支持项、所需项数、数学参数、反例与组合。SymPy 负责精确矩阵运算、多项式余式和作者侧复核。未调用远端模型。

直接相关的方法参考包括 [DreamCoder](https://dspace.mit.edu/entities/publication/86d768ab-558f-4fb1-b92e-9288de643ccb) 的可复用程序表示，以及 [程序草图与合成](https://people.csail.mit.edu/asolar/SynthesisCourse2020/Lecture10.htm) 中的候选与反例思想。本轮实现的是小型精确代数搜索，未复现这些系统的训练架构。已有 LOGOS、ARCHITECT、OLYMPUS、VIRTUOSO 在同一流程承担证据读取、路径规划、双图条件概率、参数反推及排版。

## 假设与竞争实验

### 可执行知识从哪里来

严格按 ATHENA 角色核对 CC1，版本 cc1-d7190edc0269-40731c7fc171。36 份学生卷、28,840,670 字节。重用 LOGOS 的受限公式表读取和级数审计。图形证据接受 30、弃权 4、定位失败 2。文字路径接受 16、弃权 18，另有相同的定位失败 2。通过审计的视觉读数只形成一组一致规则。重复印刷同一张公式表不能算作发现了 30 条规律。

学生卷中的正余弦导数和乘法规则成为可调用定义。对给定的 u、v 和变化量 a、b 枚举 16 个二值输入，用四列 uv、ub、av、ab 求唯一精确系数。另 16 点检查，重叠、欠秩、非整数输入和冲突均拒绝。用导数规则得 (0,1,1,0)，用人为提供的有限变化定义 (u+a)(v+b)−uv 得 (0,1,1,1)。两个结果分别用于连续和离散反推。各自另取 256 个点，使用匹配的规则均通过 256 个，交叉套用均为 0。该网格刻意不含零变化，适合区分乘积交叉项。未授权或缺少证据时作者入口停止，没有隐式 CAS 降级。

可执行规则的来源在 XI 阶段已存在。XV 的增量是把正向变化转成反向构造和实际测验。删除规则会令这条依赖证据的路线停用，不能由此断定人工实现同一规则无法构造这些题。没有从学生卷答案中学习评分法。CC2 请求仍为 REQUEST_ONLY，新增 0。请保管方按原 ORACLE-XI-CC2-request.json 补充来源、使用权、家族近重复、混合页、角色、签名及撤销证据。禁止独立评估进程调用作者入口。

### 逆向搜索

给出候选原函数或状态分数的精确变化列，按支持项数量递增枚举。先用独立行解系数，再把剩余每一行作为可能的反例。只接受全部残差为零的最短解。多个等长解依赖枚举顺序，最短性只对当前基和上限成立。

连续实验枚举 sinᵃ(x)cosᵇ(x)，a+b 为 3、4、5，非负整数，合计 15 个目标。用 sin²(x)+cos²(x)=1 约化。只有单项候选时成功 3/15，最多三项的周期基成功 12/15，失败为 cos⁴、sin²cos²、sin⁴。三个失败目标都有正的周期积分，周期原函数不可能存在。初次失败后允许常数导数方向对应的 x，搜索达到 15/15。研究者提供了这一修复动作。软件决定是否使用、与哪些周期项配合及系数。该试验只衡量积分构造，不等于试题通过率。人工指定的单项可解目标会在教学环节因缺少多项推理被拒绝。用另一条链式微分路径校验恒等式，数值中点求积检查归一化和尾概率。

离散实验先给出循环四步的净变化，再搜索由两个状态量的平方、乘积形成的两项计分函数。要求两个系数都非零，精确成立且分数复杂度受限。种子 0–11 中 9 个成功，3、8、9 在 120 次预算内失败。保留三次弃权。以种子 3 生成 40 分卷，失败后跳过相同计分池，改选多项式，仍能组成卷。这只说明组卷可恢复，原计分任务继续记失败。

### 覆盖和计分

先在空白预算中选择任务、图形题数量、分值与重叠代价，再调用相应构造器；遇到无解或分页不合格时重新规划。没有导入 VIRTUOSO 整卷或依赖旧题编号。研究者限定了可用活动，密度题为必选。图形数指含必要图形的题数，双图题计一次。20–40 分、两种人工框架许可、两道图形题共 42 个预算，38 个拥有候选结构。排除混合概率人工框架且要求 37–40 分时均不可行。只是预算检查，没有把 38 个候选当成已出版或正确的整卷。

| 生成来源 | 综合专题 40 分 | 微积分专题 36 分 |
|---|---|---|
| 新机制构造计分与密度数学关系 | Q3、Q4 共 16 分 | Q4、Q5 共 16 分 |
| XIV 及以前算法运行时构造 | Q1、Q2、Q5 共 11 分 | Q1、Q2、Q3、Q6 共 20 分 |
| 半自动人工六问框架 | Q6 共 13 分 | 0 |
| 固定预设整题或直接载入旧题 | 0 | 0 |

这是构造来源口径。新机制中的 16 分仍使用人工设定的提问和逐分评分框架，不能全部算作无人工设计的自主分值。若要求连教学动作都由系统从陌生材料中主动学会，则两卷均无已证实的此类题位。两份均为 6 题的专题研究卷，题数从预算推得。不是完整的 120 分 VCE 两卷。XIV 的 20/120 自主构造基线未被这两份专题卷改写。

综合卷的微积分目标为 sin⁵(x)，归一化系数为 15/8，尾概率为 43√2/64。微积分卷的目标为 cos²(x)sin²(x)，搜索得到 F(x) = sin(x)cos(x)/8 − sin(x)cos³(x)/4 + x/8，归一化系数 16/π，尾概率 1/2。第二个例子还可利用关于 π/4 的对称性。游戏题的状态分数分别为 v²−uv 和 (u²+v²)/2，203 步总变化为 −2 与 −6。直接按周期加总同样有效，最后一问不能强制学生使用较长解法。

### 重复与出版审查

初稿复用了相同随机输入，产生了旧双图；换种子后仍发现与 XIII level 相同的运动题和与 XIV 相同的配送服务题。最初只按图形加有序推理路径排除，成功绕过该过滤的候选仅互换了两个小问。最终在打分前剔除三个已知历史折线拓扑，不再允许通过调整小问顺序重新出现。配送题改用反转且相同混合权重下差额恒定的约束，仍是旧场景和人工框架。没有完成 617 题语义对齐，无法由此证明原创性。XIV 的三条件 6/12、四条件 0/12 与共现偏差保持原记录。正式研究级原创准入 0/60。

学生卷、教师稿、可编辑 Typst 和灰度检查位于 output/pdf/singularity-release 的 balanced 与 calculus 两个子目录。每套有 student/student.pdf、teacher/teacher.pdf、editable 和 review.json。author.json 只供研发使用。答题空间和选择题直接印在卷内，学生无需另取附页。所有版本留在本机，不上传试卷。只在开发阶段用学生字节分别做两图读数、速度图几何复算、计分表行列式求解和密度数值积分。计分和密度复算程序不导入作者模块。预检覆盖页数、字形、嵌入字体和 A4 边界。回读只支持本轮约定布局，不能排除所有错印。未完成实体打印、学生限时试做、课程全覆盖认证和教师盲评。封面用时按每分 1.5 分钟估算，允许 CAS 的课堂设置不代表 [VCAA 2027 考场设备要求](https://www.vcaa.vic.edu.au/assessment/vce/approved-technology) 已验证。

## CONVERGENCE 控制比较

起点 a937d3ba2d6af5de537dd66e811b495d5f5e1f7c。保留 TITAN b1e98fe59432bd58dba5eeb45d33742c68f44d91 作为 olympus 路径默认值，单独指定 apex 才使用 686c526f12c13af8123de0dcdd4771548d603469。NEXUS 仍固定 44367ad1d3711cd0e164f1b3ff8f007f0184808e。用相同的两份 XIV 学生卷和相同文件名分别在隔离浏览器上下文运行。每版独立目录，清单锁定输入字节哈希、解析提交及 run_id。比较以完整文档哈希和 record_id 为键。开发试卷已暴露，两次运行都不属于盲测。

| 检查 | 旧版 | APEX |
|---|---:|---:|
| 题目导入 | 33 | 33 |
| 分值 | 40+80 | 40+80 |
| 公式出现位置 | 190 | 190 |
| NEXUS 语义成功 | 185 | 185 |
| 可检索 | 0 | 0 |
| 控制故障更正 / 撤回 | 3 / 2 | 3 / 2 |

稳定身份 33 个。marks 与 assets 不变，question 元数据 7 个变化，涉及小问、标题框与区域。content 仅第二卷 B3 改变，修正了英文单词粘连。出现位置 ID 与规范化 LaTeX 均未变。TITAN 报告的 23/33 到 30/33 属于其已调优整题基准，与本轮导入量和公式语义指标不同。没有依据把 30/33 外推到 XIV 或 XV。

两版共同弃权为第一卷 Q7 分段，第二卷 A13 定义域、A16 根式、A20 条件概率、B2 变量及标签相连。A20 的两项复合不等式需要 NEXUS 解析条件事件并绑定两图，保留 occurrence 9aaf0b7e07b216b4:p8:89-200:Section A:20#4。TITAN 的 docs/handoff/titan-identity-evidence-v2.md 仍为提案。需要正式发布证据到入库的贯通、跨版本修订和文档撤销生命周期。未更换默认依赖或以 source_id 合并。两次各五条故障传播是受控修改后的回放，未发生真实上游撤回。新专题卷未接入正式整题验证。匿名学生材料、独立运行、结果先冻结再比较的流程仍缺协调方，独立验证 0/10 BLOCKED。

## 冻结后实验

代码提交 24fb703b94ba50cbbda6e5f8c6119c5fa455f02f 已推送并核验，再由系统熵源抽取种子 96750697211986。24 组内部运算，每组 16 个示例、8 个额外约束、32 个互不相交的测试点。生成族是缩放后的乘积差商，每第六组附加三次项。开发者知道分布，部分步长与倍率组合重复。文件 holdout.json 包含全部示例和弃权，按种子复跑 SHA-256 均为 fe27a89644b24f87382409c180c091bee9cc767654c8b7901a8509c782920fe8。摘要绑定原提交，后续提交复跑时应比较 rows 字段。

| 方法 | 32 个点全对的组数 / 24 |
|---|---:|
| 不做学习，直接复用连续规则 | 0 |
| 不做学习，直接复用单位步长规则 | 0 |
| 用同一训练集做仿射最小二乘 | 0 |
| 用同一训练集及四列双线性特征做精确最小二乘 | 20 |
| 本轮严格归纳 | 20 |

第 0、6、12、18 组含三次项，严格归纳均弃权，计入分母。两个最小二乘对照在首次实验后追加，没有参与调参。四列特征对照同样得到 20/24，说明运算归纳本身可以由常规线性代数解释。增量在证据门禁、跨任务逆向使用和反例排除，未证明软件自主发明新算法。测试对象是运算，不是教师需求、盲测整题或学生学习效果。没有将试验数据用于修改冻结程序。

## 工程核验

变更前后分支均为 feature/pedagogical-intelligence-engine。回归 100 项通过，最终的图形排重变动另复跑 XV 四项通过。新增 Python 模块 Ruff 检查通过。两份最终学生卷分别 9、8 页，教师稿各 4 页。Poppler 灰度检查与局部放大覆盖最后变化的页面，其他页用 144 dpi 灰度摘要与前一轮审阅页比较。无实体打印。两份 review.json 分别为 4e9ecf76d36b6cc90fdb46e6bddc73040c305f79beb1a361558d7fedfb67e1d1 和 44f8665fa9643470907ef0d917f2ecb66577f11c9f8b810a591ad3608086d3b9。

作者侧一次 study 用时 29.70 秒，进程 CPU 25.63 秒，四份 PDF 共 382241 字节。未采集内存峰值。付费调用、模型下载和保护材料上传均为零。未修改其他引擎核心、Split v4 或历史资产。没有自动服务或外部发布。XV 入口为命令行，XIV 工作台仍是旧版。

依赖复核沿用 XIV 清单。SymPy 1.14.0 的本机元数据为 BSD，[Typst 0.14.2](https://pypi.org/project/typst/0.14.2/) Apache-2.0。嵌入的 [Libertinus](https://github.com/alerque/libertinus) 字体依 OFL 1.1，[New Computer Modern](https://ctan.org/pkg/newcomputermodern) 按具体字面审查。 [PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html) 为 AGPL 或商业授权，Poppler、浏览器和字体的再分发条件仍需部署前核验。未作商业许可放行。

## 复现

在本机 ATHENA 工作树使用现有环境。只写全新目录。生成专题卷需要授权作者环境，先阅读中央契约并验证角色。独立评估环境不得运行本段或加载任何语料。study 执行上文两种固定研究预算。自选预算不带 study 参数。

```powershell
$mie='D:/workshop/vce-math-intelligence'
$py="$mie/engine/.venv/Scripts/python.exe"
$runtime="$env:TEMP/athena-oracle-ii-runtime"
$pub="$env:LOCALAPPDATA/athena-publishing-1"
$env:PYTHONPATH="$PWD/pie/src;$runtime;$pub"
$env:PYTHONUTF8=1;
Get-Content D:/workshop/vce-central/bin/CONTRACT.md
$s = D:/workshop/vce-corpus.cmd ATHENA status
if ($LASTEXITCODE) { throw 'CC1 unavailable' }
$state = $s | ConvertFrom-Json -ErrorAction Stop
if ($state.role -cne 'ATHENA' -or $state.version -cne 'cc1-d7190edc0269-40731c7fc171' -or $state.available -ne 36) { throw 'CC1 mismatch' }
$out = "output/pdf/singularity-$([guid]::NewGuid())"
& $py -I -B -c "import sys;sys.path.extend([r'$PWD/pie/src',r'$runtime',r'$pub',r'$PWD/pie/tools']);from singularity_run import main; main()" $out --study
if ($LASTEXITCODE) { throw 'authoring stopped' }
Get-FileHash "$out/*/review.json" | Format-List Path,Hash
# 自选示例可将上一条生成命令的 --study 替换为 --marks 36 --seed 6 --visuals 2 --focus calculus --no-frame
```

内部无检索实验和回归使用上面设置的 Python 环境。外部保管方需另行安排隔离盲评。以下复验只读取合成实验数据。

```powershell
& $py -I -B pie/tools/verify.py $mie -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
$sample = "output/pdf/singularity-hold-$([guid]::NewGuid()).json"
& $py -B pie/tools/singularity_holdout.py $sample --seed 96750697211986
@'
import json,sys,sympy as sp
data=json.load(open(sys.argv[1]))
for degree in (1,2):
    valid=0
    for r in data["rows"]:
        def row(t,degree=degree):
            u,v,a,b=t[:4]
            return [1,u,v,a,b] if degree==1 else [u*v,u*b,v*a,a*b]
        m=sp.Matrix(list(map(row,r["train"])))
        y=sp.Matrix([t[-1] for t in r["train"]])
        w=(m.T*m).inv()*m.T*y
        valid+=int(all(sum(x*y for x,y in zip(w,row(t)))==t[4] for t in r["test"]))
    print(degree,valid)
'@ | & $py -B - $sample
```

联调需要前一轮两份原始合成学生卷保留在 output/pdf/olympus-press/student，脚本先验 SHA 后读入。两次运行的 methods-audit 目录取自各自控制台输出，按旧版、新版顺序传给比较程序。生成器和独立求解器不得共享作者目录。

```powershell
$deps="$env:LOCALAPPDATA/athena-titan-v1"
$env:NODE_PATH="$deps/node_modules;$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules"
foreach($mode in 'olympus','apex'){$banks="$deps/$mode-$([guid]::NewGuid())";Write-Output $banks;node pie/tools/titan_roundtrip.cjs $banks $mode |Select-String 'marks:|err:';if($LASTEXITCODE){throw 'bridge failed'};& $py -I -B pie/tools/verify.py $mie tools/convergence.py $banks $mode;if($LASTEXITCODE){throw 'contract failed'}}
# 以本次内部试验路径为例
& $py -B pie/tools/singularity_compare.py "$env:TEMP/methods-audit-wvqcsmgy" "$env:TEMP/methods-audit-re6j_atn"
```

回滚可在独立检出 a937d3b 运行 OLYMPUS。TITAN 仍可只跑 olympus 模式，APEX 属于显式启用的候选实验。保护本地证据，不执行共享分支 reset、强推、覆盖或清理。
