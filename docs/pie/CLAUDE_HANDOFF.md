# ATHENA / OLYMPUS 最终交接给 Claude

从此检查点起，Claude 统一维护 TITAN、NEXUS、ATHENA 和编排架构。交接位置为 `feature/olympus-system-integration`，未合并 main。**DEVELOPMENT · Production HOLD**。可供内部命题、复印、审核和回归。没有发布许可、独立整卷证明、通用原创认证或真实 VCE 教师背书。

## 先打开什么

1. 在已授权的 Windows 主机打开 `%LOCALAPPDATA%\ATHENA-Olympus\Methods-5549\index.html`。该目录与同名 ZIP 均属教师私有。下文以 H 代称 `%LOCALAPPDATA%\ATHENA-Olympus`。无需启动服务即可读卷。
2. 在 `5549/` 看 `exam1-student.pdf`、`exam2-student.pdf`、`reference.pdf`、`response.pdf`。两份 `*-teacher.pdf` 有解答和评分稿。`edition.json` 与六份 Typst 源用于检查和派生新版本。不得原地编辑。`bundle.json` 绑定交付版本。学生独立审阅只用根目录 `Independent.zip`，禁止提供整个目录、题解、文件来源或元数据。样本已暴露，只能回归或教师审阅。
3. 同目录 `parts.csv` 和 `qualification.json` 列出 65 个计分单元。核对 `native2-first.json`、`native2-review.json`、`first.json`、`requests.json` 和 `review.json` 区分冻结响应、回读、作者比较和最终裁定。`written.json`、`author-written-precheck.json` 和 `author-precheck.json` 记录作者侧检查。`assessment.json`、`structure-*.json`、`print-audit.json` 和根目录 `comparison.json` 供质量审查。`review-form.csv` 仍待教师填写。
4. 查看[完整证据、失败例、原始测试统计](reports/OLYMPUS_FINAL_QUALIFICATION.md)和[教师 API 参数表](../../pie/olympus/QUALIFICATION.md)。先完成下文只读检查。迁移时先恢复旧版本，再由 Claude 为新引擎另建验收记录。

## 保留的结论

|批次|结果与限制|
|---|---|
|[首次 33 题](reports/CONVERGENCE_FIRST_CROSS_ENGINE_INDEPENDENT_GRADING.md)|保留 7/120 基线、6/33 完全正确和失败归因。已暴露。正式十题是独立任务，不得混算。|
|[401 和十套](reports/OLYMPUS_METHODS_CONVERGENCE.md)|最终学生 PDF 独解 **0/120**。后九套 **288/288** 题位重复。原件留在 H 下 `methods-01`、`Review-401`。|
|[KI 对照与扩展](reports/OLYMPUS_TITAN_KI_ABC.md)|H 下 `KI-01`、`KI-portfolio-01`、`Review-KI`。不得替代首次记录或当成陌生测试。|
|[预登记 Q1](../../pie/olympus/qualification.json)|H 下 `Final-Q1` 的 A/B/C 各五套全部出卷，A/B 仅为作者对照。C 按 5549、9445、9371、5943、9654 顺序独解确认 2、1、1、1、2 分，合计 **7/600**。其余 593 分未确认，不能推断为全部做错。165 整题中 157 弃权、1 待人工、7 道选择题通过。|
|质量缺口|C 预登记结构重复 109/132，保守比较 125/132。不同题位数和指纹不能直接对比旧十套。书面局部复算涉及 492/500 分，余 8 分有反函数定义域问题。9445 卷一第 4 题渐近线和证明需复核。没有书面独解得分。卷二书面预测得分率 28.18%，参考 46.76%–55.42%。选择题缺可靠估计。图形、情境及末级小问分布偏移。|

最终学生语义、文字与图形一致性、替代证明、全部评分点、相似度、真实时间负担和教师比较都要另验。已打印成 PDF、通过契约、无高风险命中、作者核算通过均不能替代独立资格。新验收需在解题前冻结版本、样本、指标和失败处理，由独立保管人隔离检索后收取首答。不得按首答挑卷。每套需 120/120 独解及已解决的全部作者与回读问题，再走真实教学审核。保持发布关闭。

## 代码路径和权责

下表 O 为 [pie/olympus](../../pie/olympus)，P 为 [pie/src/vce_pie/oracle](../../pie/src/vce_pie/oracle)。`start.cmd` 只使用 qualification 配置。集成分支的 P 包含出版适配，不能用另一个工作树的 P 全局覆盖。

|责任|入口、流向及限制|
|---|---|
|ATHENA 教学研发|[ORACLE XVI](reports/OPERATION_ATHENA_ORACLE_XVI_METAMORPHOSIS_REPORT.md) 对应 P 下 `assessment_author.py` 等。旧 `pie/tools/studio.py` 和结构化测验可供复用。保留学习依据与候选研究，不能声称已学会真实学生错误分布。|
|OLYMPUS 调度|O 下 `qualify.batch/preflight`、`pipeline.open_batch/stage`、`engines.prepare/service`、`worker.py`。锁定 Git 归档后调用。批次保存 `inputs.json`、`contracts.json`、`negative.json`、`summary.json` 及各次尝试。作者冲突可按预登记规则用 seed + 10000 重试一次。没有根据独解结果改写首答的通道。|
|TITAN|`knowledge.connect/query` 和 `qualify.tei` 校验服务、来源及版本。课程、考试规格、蓝图、历史 facility、认知特征、结构和相似风险由 TITAN 提供。`engines.author(legacy=False)` 从 ATHENA 授权工作树取教学规则。当前路径禁用旧网页分类器。|
|ATHENA 结构和出版|`press.questions` 串起 P 下 `written_exam.outline/construct` 和 O 下 `compose.design/adapt_mc`、`choices.py`、`investigation.py`、`longform.investigations`。由约束、目标、操作、依赖和分值组合有限构件。C 为 8 道 40 分禁技术题、20 道单选和 5 道共 60 分综合题。`press.publish` 使用 P 下 `virtuoso.Question/block/group/book/inserts/render` 和 `print_review.preflight`。卷一书写 60 分钟，卷二 CAS 120 分钟，各阅读 15 分钟。公式页为自编选页。仅编译可信内部源。|
|图形与数学协作|P 下 `virtuoso.plot(fn,xmin,xmax,ymin,ymax,xt,yt,shade=...,points=...,vertices=...)` 生成矢量图。例见 `longform.arch`。作者需明确函数、有效区间、单位、刻度与条件。`duties.py`、`archimedes.py`、`qualify.author_checks` 走 NEXUS 作者义务和约束复核。作者侧证明不能写入学生通道。图形回读要另验端点、刻度、范围、阴影、跨页条件和解的唯一性。|
|最终学生回读|`readback.extract(pdf_bytes)` 按可见文字、题号、选项、分值、小问复原，`chart(page)` 从轴、刻度、矢量中心或曲线恢复局部坐标。`student_v2.one(data,native=True)` 绑定续页和显式引用，组装匿名输入。仅支持当前出版约定。未识别视觉、隐式依赖和复杂公式不能默认为正确。不能把作者坐标当作独立回读值。|
|NEXUS|`recommend.py`、`worker.py` 负责难度、数学服务、注册证明和评分调用。独立进程仅接收两份学生卷字节，禁止用作者 IR、教师答案、来源路径、语料检索、种子或提示补缺。`pipeline.compare`、`qualify.adjudicate` 在独解外部比较，`audit.inspect` 核对绑定。按小问汇总 credit，弃权留在分母。|
|数据协议|[五份 JSON Schema](../../pie/olympus/contracts-v1) 与 `exchange.py`、`bundle.py`、`contract.schema.json`。ExamBlueprint 传结构与目标，AuthorQuestion 包装 QuestionIR 与版本指纹，StudentProblem 限定可见字段，VerificationEvidence 分离作者和独解，ExamBundle 绑定整卷和证据。`exchange` 和 `bundle` 均为教师数据。任一内容变化创建新 binding，重做相关验证与审批。|

## 版本、运行与复现

|对象|固定身份|
|---|---|
|ATHENA 授权树|`feature/pedagogical-intelligence-engine` · `e121f5d192e12a0df643ba3f2712e33a68f4ad14`|
|OLYMPUS|历史 8b9f456，前置 30687c5，预登记 d6f5584，真实出卷 `c8452f2c23a9aae9dbc049a54842eddf0058a90a`，交付服务 `b583aa62281159f53a6d14ed0853789689ec9e4b`。二者的导出、工作台、测试等代码有差异。当前交接不改 PIE。|
|TITAN|`feature/titan-exam-intelligence` 发行 `9a4711cb965dbcb6cc779ad46d0a2ea840eec766`，内部代码 `f6ac848b687a5ae6025587e624a4db94cbb804dd`，`tki-a9e80586751da787`，`titan-exam-intelligence/v1` API 1.1.0。|
|NEXUS|`feature/convergence-final-integration` · `b10ce192a441e6aa6f1b2d19adb42351bbc8e6d4`，`nexus-math-service/v1`、`student-problem-input/v2`、ARCHIMEDES 同版。`engine/uv.lock` 对象 `9b64ea092abd2e94785f40ada598549e157cf1fa`。|
|交接时另见远端|TITAN `3329e291d642f3bc6dae098d92e4a45bc660ef24` 仅另做依赖复核，见 H 下 `Final-Q1-3329e29.json`。NEXUS `34417fbff414d15df1c5210ca0676e67e9c42ad1` 未在本批验收。不得改写 Q1 的锁或把结果归给新版本。|

O 的 `acceptance.json`、`handoff.json`、`ki_protocol.json`、`extension.json` 记录旧实验。`engines.py` 和 `knowledge.py` 按 profile 覆盖历史设置，当前使用 `qualification.json` 中的官方课程和规格摘要、接口和依赖。Python 3.13.18、SymPy 1.14、Z3 5.5.0.0、Typst 0.14.2、PyMuPDF 2.3 等见 [27 项版本](../../pie/olympus/qualification-requirements.txt)。版本表不含 wheel 哈希。未引入外部模型权重或付费调用。Git 只保存源码和允许的摘要，无法仅靠克隆恢复私有证据。

### 迁移核验顺序

1. 保留原主机和冻结资产。在新的受信任目录完整克隆本仓库该整合分支，保留全部历史并拉取上述三个引擎分支。需要复核旧源码时在另一个只读检出查看 c8452f2。不要切换他人的工作树。历史 70d51c5、0be54d5、1225650、0726622、f7cced1 只按原实验说明复排。
2. 只有授权保管人可迁移私有文件。先停本机工作台，备份到新的受控位置，保持相对路径，保留旧版本。教师包不含全部原始 A/B/C 记录及可用证明库。单独保留 H 下 `Final-Q1`、其他历史批次、`Methods-5549.zip`、`Methods-5549`、`studio-qualified` 全目录与各任务 `paper/review.json` 中 `archimedes.registry` 引用的 H 根部 `review-*.sqlite`。历史 `studio` 单独保留。SQLite 必须一致快照，不能在线只复制主文件。数据库含账户摘要，按凭证资产保护。无需搬运虚拟环境或发布令牌。不要复制共享语料、开发缓存、用户身份或秘密到公共 Git。
3. 仅检验包时，在整合仓库根目录用已有 Python 3.13 运行 `python -I -B tools/verify_olympus_handoff.py <教师ZIP路径>`。若要检查环境，在空位置用 uv 装锁定虚拟环境。已有运行环境跳过安装。`--store` 仅适用于已停服、已导入五套卷的可信副本，隐含 `--runtime`。只恢复 ZIP 时可先单独使用 `--runtime`。脚本不调用语料、评分、HTTP 或外部服务。

```powershell
$h = Join-Path $env:LOCALAPPDATA 'ATHENA-Olympus'
$zip = Join-Path $h 'Methods-5549.zip'
$v = Join-Path $h 'Methods-Q1-runtime'
$py = Join-Path $v 'Scripts/python.exe'
if (!(Test-Path -LiteralPath $v)) {
  uv venv --python 3.13.18 $v
  if ($LASTEXITCODE) { throw 'venv' }
  uv pip install --link-mode copy --python $py -r pie/olympus/qualification-requirements.txt
  if ($LASTEXITCODE) { throw 'install' }
}
& $py -I -B tools/verify_olympus_handoff.py $zip
if ($LASTEXITCODE) { throw 'archive' }
uv pip check --python $py
if ($LASTEXITCODE) { throw 'dependencies' }
& $py -I -B tools/verify_olympus_handoff.py $zip --store $h
if ($LASTEXITCODE) { throw 'store or runtime' }
```

4. 作者工作树必须由获准客户端保管，`OLYMPUS_AUTHOR` 指向指定分支和 SHA。先读 `D:\workshop\vce-central\bin\CONTRACT.md`。仅在获准 ATHENA 工作树用 `D:\workshop\vce-corpus.cmd ATHENA status`，要求退出码 0、有效 JSON、角色 ATHENA、版本 `cc1-d7190edc0269-40731c7fc171`、36 项。Claude 接管维护不继承其他角色的数据权限。新主机无许可时只做离线包检查，不调用作者端。禁止跨角色借权，独解必须关闭检索。`engines.author` 仍附加旧发布目录 `%LOCALAPPDATA%\athena-publishing-1` 与 `%TEMP%\athena-oracle-ii-runtime` 到隔离解释器的搜索路径，须核实来源。干净异机全链路仍待验证。不要设置 `TITAN_KI_DATA`。
5. 在原主机运行 `pie\olympus\start.cmd`，单实例访问 http://127.0.0.1:8771/olympus 。本机输出教师令牌，勿分享或存入网页。若在授权新主机恢复了原始批次但没有工作台记录，可按[运行说明](../../pie/olympus/QUALIFICATION.md)使用 `start.cmd intake Final-Q1` 恢复 C 组审核任务。这不能还原原评论、账号和试评历史。要保留这些必须恢复一致快照。缺证明库时不得补写伪证明。
6. 整批复排用 `.\pie\olympus\qualify.ps1 -Run ReprintUniqueName`，必须使用不存在的名字。部署脚本会实际运行 15 次组卷，查看成品无需执行。保留新时间戳、匿名 ID、版本和失败记录，不要求 ZIP 二进制重现，不能覆盖或改名冒充首测。遇版本、路径、契约、数据或哈希漂移则停止相应路径。回退仅切回先前核验过的代码和对应数据副本，不能静默换引擎。

### 复核记录

- [原始工程验收](reports/OLYMPUS_FINAL_QUALIFICATION.md)记录 PIE 114、OLYMPUS 17、部署及真实服务路径 2 项通过，NEXUS 13 项负例拒绝，Ruff 通过。综合覆盖 2818/2926 即 96.31%，含整批与工作进程，并非单测单独覆盖。375 页预检，140 页学生材料做过灰度比较，未完成实物打印和全页人工语义复核。[原 CI](https://github.com/RyanWang688/vce-exam-classifier/actions/runs/50720839641) 仅含静态和契约检查。历史回归与实机测试环境分别见 [README](../../pie/olympus/README.md) 和 [QUALIFICATION](../../pie/olympus/QUALIFICATION.md)，若冲突以当前启动脚本和资格版本为准。
- 此次交接重新检查 Git 对象、27 项安装版本、uv 依赖兼容、Ruff 和 3 项契约测试。只读核对 156 个清单条目及清单本身，四份学生文件逐字节相同，325 个计分单元合计 7/600。六条审核记录的文件绑定和关联 SQLite 完整性通过，五套展示版本都在库内。错误传入学生 ZIP 被拒绝。没有重跑原始独解、全量回归或在线 Wix。核对数据库完整性不能证明评分正确。
- 教师包 SHA-256 `6795ccf41d09a6a557d35d912f636258e66f251879017a86981fb48b2d18fc5d`。学生 ZIP `1556e7cf60bed2359dac390cabf21aed9bec64edc7f0d23980e5455f0a40476d`。5549 binding `bee5b4aeb01a636579e7b19fb4807887b71e3fdf4f2a7d756ad80ac6cb622ba5`。检查工具为 [verify_olympus_handoff.py](../../tools/verify_olympus_handoff.py)。

## 教学平台现状和扩展合同

### 已实现的边界

**题库**。根目录 `index.html` 通过 bank/driver 连接 IndexedDB `vceQuestionBank` v3，记录 schema v2。参阅 [DATA_SCHEMA](../DATA_SCHEMA.md)、[Wix 部署](../../WIX_GUIDE.md)。网站链路为 `wix/html/loader.html`、`wix/pages/vce-app.js`、`wix/public/vceHost.js`、[Velo](../../wix/backend/vce.web.js) 和 [后端核心](../../wix/backend/vceCore.js)。Wix 集合以代码为准，JSON 正文加索引，资产引用媒体库。VceQuestions/source_id、VcePapers/paper_id、VceAssets/id、VceSpecs/version、VceFeedback/id 对应题库、来源卷、媒体、规格和题库反馈。VcePapers 不是学生考试记录。VceFeedback 不代表教师对某次学生作答的反馈。

`whoAmI`、`bankGetAll/Get/GetMany/Write` 对应身份和题库操作，`assetUploadUrl/Confirm/UploadBase64/Href/Base64` 对应资源。`webMethod(Permissions.Anyone)` 经后端会员角色 Admin/Teacher 检查，CMS 仅管理员读写，后端使用 suppressAuth。不能将该通道直接开放学生。`aiStart/aiRun/aiPoll` 与 VceAiJobs、Wix Secrets 的 `GEMINI_API_KEY` 是已有外部 AI 接口。此次未调用。没有核验线上租户、班级关系或实际学校数据库。Wix 与本地 HTTP 没有已部署的身份联邦或同步。

**教师和学生**。`review.html` → `adapter.ReviewStudio` → `workbench.py`。同源 POST `/api/olympus/v2`，Bearer、JSON、回环 Origin。页面只供本机研究。`accounts(token,role,actor)` 存令牌摘要，教师按 actor 隔离。无学校单点登录、令牌过期或撤销管理。`student` 仅 `assignments` 返回空列表及 hold。无可交卷的学生前端，不能从代码推断其他系统已上线。严禁公开端口或让公网浏览器直连。

|存储和业务|当前规则|
|---|---|
|`studio-qualified/studio.db` 的 `jobs(id,actor,request,status,attempt,folder,report,error)`|`generate/list/detail/retry`。DRAFT 到 RUNNING，再到 REQUIRES_HUMAN_REVIEW 或 FAILED。中断恢复为失败，新尝试独立目录。原件位于 `<folder>/paper`，report 绑定审核文件。`artifact/exchange/bundle` 供教师下载、交换与查证。|
|`reviews(id,actor,binding,decision,note,at)` 与 `item_reviews(job,actor,binding,slot,fingerprint,decision,note,at)`|`review` 允许 COMMENT 或 REJECTED。`item_review` 允许 ACCEPT、REVISE、COMMENT。单题接受只表编辑意见。`replace` 仅 A1–A20 或 B4，派生一个子版本，不支持连续替换。新版本不得继承审批。`approve/publish/assign` 被拒绝。|
|`submissions(actor,job,binding,slot,result,at)`|`grade` 是教师对已登记选择题的 A–E 试评。服务端选择表达式并核验证明义务。没有真实学生 ID、原始作答或完整考试尝试，绝不能导入学生画像。|

### Claude 后续可沿用的逻辑接口，尚未实现

保持原平台为身份与教学记录的权威来源。下表是建议的数据关联与事件语义，不是新增 HTTP 路由或数据库。平台后端调用受控的编排服务，客户端不得提交角色、正确答案、得分、证明状态或审批权。所有跨域事件建议携带 `tenant_id,event_id,occurred_at,schema_version,actor_id`，以租户与事件 ID 幂等写入。

|扩展点|最小关联、数据流和控制|
|---|---|
|身份与试卷|学校身份映射不可变主体 ID，查验有效学籍、班级和授课关系。教师只读写获授权班级，学生仅本人。平台新增或复用 ExamVersion 关联 `job_id,binding,parent_binding,manifest_hash,student_asset_ids,blueprint_version`。分离私有教师资源。审批记录引用 binding、审阅人、证据摘要和时间。只有未来门禁全过后才可签发可撤销的 Release 与 Assignment。|
|个性化随堂测试|平台按已授权的薄弱知识点、近期见题、时间和无障碍需求生成匿名规格，映射 TITAN 版本化知识点和 ATHENA 结构化控件。现有整卷 API 不接受任意小测规格。优先复用 assessment_author，缺能力时返回未支持。教师预览后才可分配。保留题位、题版和课程映射。|
|学生作答|Assignment 绑定班级或学生、release、开放窗口与次数。Attempt 绑定 assignment、learner、binding、序号和服务器时间。Response 以 attempt、slot、part、revision 追加原始答案或私有附件摘要。服务端检查归属、截止和并发版本，提交后封存。学生下载只用白名单、短时签名与本人授权。|
|评分及错误诊断|NEXUS 依据可信版本返回逐点评分、证明、错误假设、置信与弃权。GradeEvent 绑定 response revision、rubric hash、solver version、证据与复核人。保留人工修订链。答对与推理质量分开，未作答、缺图、题面歧义、系统弃权、错误答案分开。教师反馈关联 attempt/part/grade_version、可见范围与发布时间，不回写题库反馈。|
|掌握度与报告|将已复核的计分点映射到 TITAN 知识节点和版本，保存证据量、难度、时间、置信区间与模型版本。弃权、重复练习和试评不能按独立错误计入。按学校时区生成周、月、年度快照，显示覆盖、趋势、薄弱项、样本不足及教师建议。改分、撤卷或更正映射时可重算并保留旧版血缘。学生仅看本人已发布内容。|
|AI API|沿用后端任务队列，新增用途、授权主体、脱敏策略、服务商及模型版本、配额、幂等键、重试上限和审计。密钥限服务端。默认关闭付费和外发。禁止把 CC1、封存资料、教师键、可识别作答或独解上下文交给外部模型。模型建议先经教师审核，不写入正式得分或发布状态。|

后续架构变更与版本验收交由 Claude 统一决策。本交接仅整理现有产品基础和迁移检查，未启用新教学平台、学生发布或后台自动化。
