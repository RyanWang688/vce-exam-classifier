# OLYMPUS · Mathematical Methods

仅本机内部审阅，Production HOLD。双击 start.cmd，复制控制台发出的教师令牌，到 http://127.0.0.1:8771/olympus 登录。选择流量、401、局部版本 0。提交后点左侧记录切换六份 PDF。可记录意见或驳回。B4 局部版本 1 把避免溢出的单侧约束改为同时保证储量下限的可行性判断。版本 2 使用另一种下限。更大整数复用奇偶条件。

复用原 Studio 的处理器和出版模块。8771 审阅进程只接受 v2 写操作。旧版编辑器另用原启动程序。Wix 分类器有源代码，没接入学校身份、班级授权库或课后评价服务。暂不开放学生交卷或批准发布。仅适合使用非个人测试账号的受信任操作员，不能把本机当成独立保管环境。

管理员在根目录运行 `pie\olympus\start.cmd student demo` 签发学生测试令牌，或 `pie\olympus\start.cmd teacher reviewer2` 签发另一个教师令牌。控制台只显示一次，SQLite 存摘要，重启仍有效。没有学校级撤销或轮换接口。请勿公开端口或在学生电脑部署作者服务。

## 接口

同源 POST /api/olympus/v2，Content-Type 为 application/json，Authorization 为 Bearer 后跟令牌，Origin 使用实际回环地址和端口。

```json
{"action":"generate","args":{"seed":401,"domain":"rates","variant":0}}
```

|action|args|结果|
|---|---|---|
|generate|seed、domain、variant|id，domain 取 rates 或 proportions|
|list|空对象|本人最近 30 项|
|detail|id|摘要、证据、逐项状态、审核记录|
|artifact|id、name|PDF，名称取 exam1-student、exam2-student、exam1-teacher、exam2-teacher、response 或 reference|
|exchange|id、paper|卷号 1 或 2 的教师交换对象|
|review|id、binding、decision、note|COMMENT 或 REJECTED，理由必填|
|retry|id|仅失败任务|
|assignments|空对象|仅学生，当前无获准分配的任务|

同一操作者、代码和输入复用任务 ID。串行队列，上游调用限时 180 秒。%LOCALAPPDATA%/ATHENA-Olympus/studio 保存数据库和独立尝试目录。中断后需 retry，从头重建一份新尝试。禁止越权读取、覆盖答案、直接写分、批准和发布。

[交换模式](contract.schema.json)配合 exchange.py 语义检查。规范字节为 UTF-8 JSON，键排序、无多余空白、禁止非有限数、不转义非 ASCII。有理数由 div 和 integer 表示。仅 worker.py 支持的运算子集可求值。请勿编译用户提交的 Typst 或执行字符串。绑定覆盖整版及发布文件，不能代替签名认证。最终适配器将教师结构中的有限子集转为 MathTaskSpec。盲核验只发送学生 PDF 的可见重建与随机 ID。v2 尚待共同签收。

## ARCHIMEDES 更新

另需本机 Git 对象 12256503bdf006021d55edb2aa0805b612a1e35b。原始冻结协议中的 NEXUS SHA 保持不动。旧版只用于复现首答、可行性和结构计算对照，后续工作台采用新版结构化证明做展示。每次创建新 SQLite 研究登记库，不与学生账户相连。新版服务缺失或反例通过会停止任务。审核报告的 archimedes 字段、同级 arch-*.json 和批次 negative-v2.json 保存新证据。历史目录上新增的对照文件不参与原始摘要。版本管理采用有序追加。官方盲测另需保管方和权限分离。

## 环境与复现

本机 Windows、Git、Node 24、Python 3.13、原 ATHENA 出版环境与 NEXUS 锁定解释器。Git 对象库须有 acceptance.json 的三个提交。保持原 ATHENA 工作树在 e121f5d 且干净，CC1 只能从获准工作树访问。按合同验证角色和版本，失败停止。新主机需要管理员配置 CC1。可在 NEXUS 锁定检出的 engine 目录用 uv sync --frozen 建立独立环境，另需原有 PyMuPDF 和 Typst Python 0.14.2，实测内嵌编译器 XMP 为 0.14.0。启动器支持 OLYMPUS_PYTHON 和 OLYMPUS_AUTHOR。未在第二台设备上验收。没有修改 NEXUS 环境。

在整合仓库根目录运行。选择不存在的批次名。已有 methods-01 作为本机回归依据，不要覆盖。无历史资产时可新建批次，不能把新运行标为首次历史记录。

```powershell
$py='D:/workshop/vce-math-intelligence/engine/.venv/Scripts/python.exe'
$pub="$env:LOCALAPPDATA/athena-publishing-1"
$runtime="$env:TEMP/athena-oracle-ii-runtime"
$env:PYTHONPATH="$PWD/pie/src;$runtime;$pub"
$env:PYTHONUTF8=1
$env:OPENBLAS_NUM_THREADS=1
$homeDir="$env:LOCALAPPDATA/ATHENA-Olympus"
$env:OLYMPUS_AUTHOR='C:/Users/YueWang/.codex/worktrees/athena/vce-exam-classifier';
& $py -B pie/olympus/pipeline.py methods-replay
if ($LASTEXITCODE) { throw "batch failed" }
& $py -B pie/olympus/audit.py methods-replay
if ($LASTEXITCODE) { throw "audit failed" }
& $py -I -B pie/tools/verify.py 'D:/workshop/vce-math-intelligence' -c "import sys,unittest;sys.path.extend([r'$runtime',r'$pub']);r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('tests'));sys.exit(not r.wasSuccessful())"
if ($LASTEXITCODE) { throw "regression failed" }
$env:OLYMPUS_FULL=1
Set-Location pie/olympus;& $py -B -c "import coverage,unittest
c=coverage.Coverage(data_file=None,source=['.'],omit=['*test*'])
c.start();r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('.'));c.stop();v=c.report(show_missing=True);print(v);exit(int(not r.wasSuccessful() or v<95))"
if ($LASTEXITCODE) { throw "test or coverage failed" }
```

最后一项需要本机首次私有文件，单独测量整合包，含隔离进程适配器路径。重放比较 edition.json 摘要。匿名 ID 和时间戳会变，预测文件应独立保存。回滚时停止服务，在干净分支审查逆向提交。保留数据库、旧批次、预测和原语料。
