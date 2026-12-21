# PROJECT SINGULARITY · 中央语料 CC1

2026-12-13 ｜ 本地研究 ｜ Production HOLD

## 使用入口

先读 [Corpus Access Contract](../../../tools/central_corpus/CONTRACT.md)。项目根目录的 AGENTS.md、CLAUDE.md、GEMINI.md 以及此机对应的用户级说明均已配置。用户级指令限定仓库、分支和引擎。学校账号、原始聊天、Git 工作树及实验缓存均不承担运行时定位。已安装的入口通过标准库和本机 Python 运行。

- 固定根目录 `D:\workshop\vce-central`，版本 `cc1-d7190edc0269-40731c7fc171`。字段索引、对象和试卷留在本机。使用完整哈希，不以名称、年份、压缩 CRC 或短前缀代替 SHA-256。
- 互动发现可执行 `D:\workshop\vce-central\bin\corpus.cmd ATHENA status`。该旧启动器在 Windows 上可能吞掉错误退出码，已保留原件。自动化固定改用 `D:\workshop\vce-corpus.cmd`，同时验证退出码和返回内容。下例仅用于 ATHENA。其他客户端在自己的分支使用自己的角色、版本和数量。
- 数据访问为当地研发用途。禁止访问者绕过入口，禁止将原文、教师答案、页面、索引或内部数据发送到外部模型。独立挑战完全隔离语料检索。当前没有正式 NEXUS 整题联调或盲测试验。

```powershell
$r = & D:\workshop\vce-corpus.cmd ATHENA verify
if ($LASTEXITCODE -ne 0) { throw "Corpus refused" }
$v = $r | ConvertFrom-Json -ErrorAction Stop
if ($v.role -ne 'ATHENA' -or $v.version -ne 'cc1-d7190edc0269-40731c7fc171' -or $v.available -ne 36 -or $v.verified_bytes -ne 28840670) { throw "Unexpected corpus" }
```

## 保存及来源

原件 `D:\OneDrive - The University of Melbourne\Desktop\训练\Exam Training.zip` 为只读 Archive，完整本地顺序读取成功。另在稳定根目录 archives 按完整哈希保存只读 ZIP。原件、独立副本和恢复副本 SHA-256 一致。学校账户失效后，本地研究入口不需要回源。

|身份|SHA-256|
|---|---|
|Exam Training.zip|d7190edc0269c38b0a243528366b401b522263830c962f646ce410afc9b84b6e|
|Split v4|40731c7fc1717bee89ad5d9f81d05b3d20e4a29597b6e1aadccb89c8925efc38|
|发行封印 seal.json|5fd47c89e22211c7d663e2a36c9caf692a872fc3cb4228160b3e16465f74ea0e|
|NEXUS 进一步筛选列表 student.sha256|6bcea78530db43db230410965f1c2d5bf48c07037fbdf62597b1d12fb296763b|
|历史采集方元数据清单|9cfa9ebad2c36bb0872d14a2fb124e3479307aa6adfe3c73daaa02efe710bd4f|

保管方文件级记录在根下 ledger/v2/原包完整哈希/inventory.json、loose.json、complete.json，以及 releases/版本号/split.json、review.json、stats.json、grants.json、student.sha256、seal.json。seal 固定清单和账本摘要，学生白名单独立固定。首轮使用了多一层的相对目录，产生 1,686 条假新增。保留首轮账本但未发布，v2 去掉外层后逐文件路径和 SHA 全部一致。发布不使用可变 latest 指针。

### 原包盘点

|口径|结果|
|---|---:|
|ZIP 原始字节|856,664,910|
|外层条目，含目录|1,837|
|外层文件 / 展开字节|1,686 / 1,020,301,233|
|嵌套 ZIP / 内部文件 / 额外展开字节|13 / 52 / 44,368,194|
|平台元数据文件|286|
|文档条目|1,439|
|PDF / DOC / DOCX，按扩展名|1,206 / 129 / 104|
|试卷候选 / 答案或教师材料候选 / 报告候选|695 / 689 / 17|
|辅助材料 / 身份未决|34 / 4|
|唯一文档哈希 / 重复条目 / 重复组|1,347 / 92 / 92|
|同名异内容组 / 可能同卷异版组|43 / 24|

先在内存按边界解包并校验 ZIP CRC 和文件哈希。屏蔽绝对路径、路径穿越、保留设备名、数据流、符号链接、加密、同目录大小写冲突及过量展开。磁盘文件名只由内容哈希构成。匹配历史封存的条目不落地为单独对象。所有待审、答案及报告均不进入研发白名单。候选角色依据文件名、路径和清单推断，多个标签按优先级归一。版本候选只使用可识别的年份、出版商、学科和卷号，可能合并不同场次，未证明逐页等价或内容新颖。

外层及嵌套 ZIP 均无 CRC 失败。12 条文档格式告警中，10 条 .doc 实为含 word/document.xml 且 CRC 正常的 OOXML 容器，一条 .pdf 为 HTML，一条 .docx 只有 162 字节且非可识别的 DOCX。后两条不可直接按声明格式使用。其余通过 1,205 个 PDF 首尾检查、119 个 OLE 头检查和 103 个 DOCX 容器检查。未验证全体逐页渲染、公式或语义无损。

出版商和年份均按 1,439 条文档统计，含重复、答案、报告，优先沿用已匹配历史身份。推断出版商 MAV 272、Heffernan 279、NEAP 184、Kilbaha 124、TSSM 106、Insight 94、Engage 70、TSFX 34、QAT 30、IARTV 28、SACE 25、VCAA 24、FHS 23、Legac 22、ExamPro 13、Elite 12、Triumph 12、Girton 8、TWM 8、CSE 4、Puffy 4、AEA 2、Wantirna 2、未知 53。年份覆盖 1993–2026，未知 22。逐年如下。

|年份段|从首年起逐年条数|
|---|---|
|1993–1999|1, 10, 13, 10, 10, 12, 6|
|2000–2009|24, 12, 18, 36, 44, 50, 87, 51, 44, 39|
|2010–2019|65, 40, 41, 44, 42, 36, 71, 63, 54, 85|
|2020–2026|62, 43, 39, 51, 74, 55, 54|

## 历史继承和准入

- Split v1、v2 均 615 个身份，v3、v4 均 879 个，前三版没有 v4 以外的哈希。未改动任何分割。历史原目录 1,424 个文件相对路径和大小均与 ZIP 主目录相符。此处不推断所有历史非 Dev 字节一致。
- 全部 879 个登记路径存在。548 个 Dev 原文件 SHA 均匹配。331 个封存历史路径只查存在性及冻结身份，未打开旧文件。对用户重新授权的输入包做机械完整性核验，命中 Dev 444、Val 87、Holdout 84，合计 615。原包不含另 264 个补充身份，其中 Dev 104 已单独保存，blind_itute 85 与 blind_vcaa 75 按封存规则仅保留清单引用，旧文件丢失时不能从 CC1 恢复这 160 份正文。
- 历史独立采集清单 320 条，282 个哈希在 v4 内，其中 18 个也在原包，264 条 unique 全部在 v4 内。其余 38 个未列入 v4 的历史条目没有准入。没有扫描未经授权的外部候选或答案目录。
- 原包中有 732 个哈希在 v4 外，636 个答案或教师材料候选、17 份报告、30 个辅助材料、45 个试卷候选和 4 个未决。不能据此判定新增 732 份试卷，未发现超出本次 ZIP 的 OneDrive 散件。新增准入 **0**。近重复、历史家族、版权和来源审查仍待授权的保管方完成。
- 548 个 Dev 中先排 22 份 SACE、22 份报告、11 份别名或格式风险、6 份样卷，TITAN 剩 487 份。ATHENA 再限官方 Methods 正式卷 36 份。NEXUS 对这 36 份共 804 页检查附件、加密、批注、文本密度、学科标识及教师材料信号，2 份文本不足、2 份有批注，剩 32 份。筛查不能保证无隐含答案。任一异常立即停止该对象使用。

## 验证、持续发现与灾难恢复

角色底层读取测试成功，TITAN 487 份 322,994,040 字节，ATHENA 36 份 28,840,670 字节，NEXUS 32 份 24,689,288 字节。三组分别在打开文件之前拒绝另 392、843、847 个历史身份，验证跨角色同一文件字节相同、短 ID、未知、答案别名、越界、篡改与隔离。安装后从实际 ATHENA 工作树完成校验、目录和单对象读回。用 ATHENA 身份在 TITAN 与 NEXUS 工作树均被拒绝，新启动器退出 1。Claude、Gemini 客户端没有亲自返回回执，无付费调用。不能据角色程序测试声明外部客户端已读取，或保证未来每个客户端都会自动加载所有指令。

中央目录和恢复目录采用 Windows NTFS ACL，当前用户 RX、SYSTEM 完全控制。已实测打开写句柄被拒。没有更改 OneDrive、微信目录、原始开发缓存或其他工作树的权限。共用同一登录用户时无法强制隔离不同进程，拥有该用户权限者仍可能直接访问非公开文件或更改 ACL。独立盲测需另行使用独立身份或隔离执行环境。已建立 .deletion-frozen，并调用 TITAN research_assets.py 在独立 protection/vault 注册 raw_corpus、never_delete、split_sha_only，避免覆盖已有登记。原中央登记簿未改动，额外本地恢复副本由 CC1 管理。

以下命令限获准保管方，研发角色只运行上面的角色命令及无数据回归。Python 3.11+，额外学生页检查使用已有 PyMuPDF 环境。发现程序在显式运行时核对源目录、检测增删改及新包成员差异，不设后台服务。来源不可用不影响已发布版本。禁止将变更写入既有只读版。新批次先在新的受限候选根保存原包、核验哈希、建立冻结标识，保留文件索引，全部隔离。复核后方可签发新策略和摘要，既有 Agent 入口不会自动切换。

```powershell
python -I -B tools/central_corpus/test_public.py
python -I -B tools/central_corpus/discover.py 'D:\OneDrive - The University of Melbourne\Desktop\训练'
python -I -B tools/central_corpus/recovery.py live D:\workshop\vce-central
python -I -B tools/central_corpus/recovery.py verify "$HOME\vce-corpus-recovery\cc1-d7190edc0269-40731c7fc171"
```

C 盘恢复副本位于 `%USERPROFILE%\vce-corpus-recovery\cc1-d7190edc0269-40731c7fc171`。只保留原包、发行账本、冻结标识和原包缺少的 104 个 Dev 对象。重读恢复包并在内存重建 1,176 个对象，另验 104 个对象。中央共 1,280 个内容对象、931,686,864 字节。未执行整机还原或向空磁盘实际写入演练。需要恢复时，保管方以 recovery.py restore 后接恢复源及新建的受限空目录，校验后从本提交重装 bin 和启动器，单独登记保护并恢复只读 ACL。禁止覆盖在用路径。恢复前暂停入口，回退始终保留先前版本和原件。

**灾备缺口仍在。** C 与 D 同属磁盘 0。设备损坏、失窃或同用户恶意操作可能同时破坏两份。当前未找到独立物理备份位置，没有把原卷发往外部服务。需要经授权的独立离线介质和封存资料专门保管安排。
