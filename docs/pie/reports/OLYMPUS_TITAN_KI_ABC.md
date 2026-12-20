# OLYMPUS · Mathematical Methods 整卷联合研究

**内部开发，Production HOLD。** 主实验按 [冻结方案](../../../pie/olympus/ki_protocol.json) 执行。卷二课程配比有改进。卷一、图形干预的联合判据、跨卷结构泛化和独立证明仍未过关。不得用于正式陌生十题验证。历史 33 题的 7/120、6/33 及原始证据保持独立。

## 数据与版本

- 历史出版基线 8b9f456，旧 TITAN 70d51c5。A 仅重放原输入，核对历史整版摘要。B 和 C 从 c0a6d3e1ebc04c6b339612ffa1946b33e23f4a43 的 TITAN-KI v1、tki-227416690a928238 获取正式知识。保留原课程公式规则的授权入口。新路径不从 index.html 读取课程主题。全程本地执行。
- b992085 预登记，9dd0717 冻结 A/B/C，e912553 冻结扩展。401、479、523 同种子配对，均为 40+20+60 分。D 为另列的 677、757、919。每套两个学生卷、两个教师卷、公式表和答题卡，共 72 页。12 套合计 864 页程序灰度预检。未进行实物打印和全部页面的教师目检。
- [逐套数字、版本和冻结哈希](olympus-ki/study.json) 中 papers 依次为超范围指标数、四域分值份额与均值的 L1 距离、含图题分值占比。B401 的[第一卷结构](olympus-ki/B401-structure-1.json)和[第二卷结构](olympus-ki/B401-structure-2.json)供 TITAN 复核课程映射。依赖是作者侧标注，禁止传给独立求解器。

## 配对结果

|组别|卷一超界数 / 平均 L1|卷二超界数 / 平均 L1|卷二图形分值|后两套重复题位|学生卷首测 / 新版独解，每套|
|---|---|---|---|---|---|
|A 历史|5 / 0.2750|4 / 0.1125|12.5%|64/64|0 / 3 分|
|B 知识和规划|5 / 0.2333|3 / 0.0500|30%|56/64|0 / 1 分|
|C 减少图形|5 / 0.2333|4 / 0.0500|12.5%|56/64|0 / 1 分|
|D 扩展探索|5 / 0.2417|3 / 0.0500|30%|57/64|0 / 1 分|

B 卷二三对均同时降低超界数和 L1。卷一三对均未同时降低，两项必须共同改善。B479、C479 的首选预算无法构造可识别系统，保留拒绝记录后重规划。C 用端点条件替代校准图，接近将占比减半的目标，仍有 4 项超界。A 到 B 同时改变数据与规划器，无法把差异单独归因于知识服务。C 与 B 共享大量试题，不能把十二套当作独立样本。

B401 的四域分值为 30、18、45、27。课程图谱校验范围，官方分值先验约束预算，历史易度参与选择逆求或求变化率，误解统计给错误选项排序，视觉先验参与选择表示。NEXUS 构造可行参数，ATHENA 选择复合顺序、目标和约束。B5 从读校准图、构造变化率、由总量反求时长，推进到换规则比较和参数不等式。图像含数学信息，但图形类型仍集中在函数曲线、离散映射与直线校准。学生版没有附送隐藏坐标或解法。

按预登记指纹比较数学家族、领域、分值序列、依赖、图形角色和运算，B 仍有 87.5% 重复。沿用旧指纹为 57/64，去数字文本相似度超过 0.9 的有 62/64。旧十套的 288/288 保留原口径。D 在 18 个题位上排除了重复的复合次序、附加运算和目标组合，整题重复仍有 57/64。KI 逐题检索中 A 有 3 个 near_duplicate 和 3 个 similar，B、C 各有 0 个 near_duplicate 和 3 个 similar，每组 96 题位。分词、数学记号与共用术语影响结果。未完成历史 617 题的结构排重，全部保持 DEVELOPMENT。

易度分析从 397 项记录筛得 231 项 2023 年起精确关联样本，按年份留出。NEXUS f7cced1 基准实现得到 MAE 0.1783，对照均值 0.1785，RMSE 0.2181，对照 0.2178，秩相关 0.0723。B401 卷一和卷二估计得分率 0.5298、0.4596。模型区分力很弱，实测难度和区分度均未知。

## 证据与 NEXUS 交接

1. 作者侧 ARCHIMEDES 12256503 逐项执行 20 个选择题结构任务和全部 100 分书面题任务。十一套有 98 分涉及已核对的数学子结论，另 2 分涉及反函数分支，919 有 100 分涉及局部检查。证明某个等式或复算作者提供的化简式不足以证明建模、解的完备性、评分点和整题答案。不得将局部检查计入独立验证。
2. 首测仅从学生 PDF 恢复文字、图形和小问。A401 的 32 道弃权由 26 道定理范围不足、3 道开放证明或作图、3 道视觉提示触发组成。I4、A7、A16 被求解器误判缺图。B401 分别为 28、3、1。首测无可核实分数。缺失小问和弃权保留为不同状态。
3. f7cced1 只能向运算入口传标量和有图标志。07266220d6618fb044d26e62a22aa804cbb93de8 接收 student-problem-input/v2。独立进程只读匿名学生 PDF 字节，恢复考试说明、题干、表达式、选项、小问、跨页条件、曲线轨迹与两组离散点。仅从可见引用恢复依赖，隐式关系及复杂公式恢复尚不完备。native-first 保留早期跨页重复结果，native2-first 保留修正后的新增复测。均先冻结预测再比对。无缺图报错不证明已理解坐标。仍是同主机进程隔离，缺外部盲测保管。
4. 复测采用原题分母。核对选项、题号、已冻结计算结果、证明标识、结构核验与印刷教师键。12 套总计 18 个一分选择项符合条件，书面题没有自动得分。A401 通过 A1、A2、A7，B401 通过 A4。B401 有 30 道 unparsed_general_math。请 Gemini 优先检查未解析表达式、图形实际消费、逐问证明与极限方向。919 的 I2 返回 solved，却把水平渐近线报为无穷大。作者侧复核正指数项在负无穷的极限为零，渐近线应为 y=3。反函数形式等价，仍须人工评分。请隔离此已曝光诊断，勿作盲测。没有改动 NEXUS 或收到 Gemini 人工确认。
5. 历史 709 第 I6b 的复算曾误用固定积分区间，责任在 ATHENA。现从每个显式条件提取运算与上下限。10 套历史和 12 套研究卷同族复算均通过，篡改下限的负例触发冲突。原始误报保留在本地 replay-3fc9823fffff4385aba89b1fbb5fee33。补充复算台账 SHA-256 为 3482876144907759cb4f982f766b6474bdf7cc0eaa3779406460268dc5c5bd97。

## 工程复核

原 PIE 回归 114 项通过。OLYMPUS 第一轮覆盖率 80.67%。补测包括隔离工作进程、依据原始印刷稿重建评分记录、篡改积分下限、重新排版和独立复测。一次整批运行中归档断言把内存中的整数年份键同 JSON 字符串年份键直接比较而失败，改为回读落盘结果后比较，修复后证据组 4 项通过。分批覆盖率合并为 2118/2213 条语句，即 95.71%，不是单次全绿运行。复排测试仅在整版摘要一致后挂接旧证据，单独的重求解保存在新目录。两类回放均不增加独立样本量。

在下述环境中可用以下命令重跑当前整组验收。测试依赖本机保留的原始研究版本。

```powershell
$env:OLYMPUS_FULL='1'
python -B -c "import coverage,unittest,sys; c=coverage.Coverage(data_file=None,source=['.'],omit=['*test*']); c.start(); r=unittest.TextTestRunner().run(unittest.defaultTestLoader.discover('.')); c.stop(); v=c.report(show_missing=True); sys.exit(not r.wasSuccessful() or v<95)"
```

## 工作台和复现

运行 [start.cmd](../../../pie/olympus/start.cmd) 后使用本机教师凭据打开 http://127.0.0.1:8771/olympus 。工作台额外使用结构建议版本 289f67e351a1ec3c037f9f76fa8128d77ffd6078、tki-a9e80586751da787，在可实现的校准模型中选择兼容组合。卷二整卷权重按最大余数法分配到选择题得到 6、2、8、4，这是设计估计。建议版未混入上述对照。浏览器实测教师生成、读取 PDF、写评语成功，学生无可见发布稿。该工作台单次试跑复测 2/120。

在本机既有 OLYMPUS 运行环境使用 start.cmd 的解释器和路径，须具备相应 Git 对象、授权 ATHENA 工作树、CC1 和历史 methods-01 基线。每次选择全新目录名。以下在 pie/olympus 中运行。旧版复现按相应冻结提交执行。输入或版本不一致立即停止。

```powershell
python -B study_ki.py new-abc
python -B -c "from engines import HOME,NATIVE; from evaluation import analyse; from bridge import replay; p=HOME/'new-abc'; analyse(p); replay(p,NATIVE)"
python -B portfolio.py new-extension
python -B -c "from engines import HOME,NATIVE,prepare; from bridge import shadow; from audit import inspect,read; prepare(NATIVE); b=HOME/'new-extension'; [shadow(b/str(t['seed']),*inspect(b/str(t['seed']),t['report']),NATIVE) for t in read(b,'summary')]"
python -B review_pack.py new-copy-of-frozen-study
```

最后一条只重打包已有 KI-01 和 KI-portfolio-01。目录均位于 %LOCALAPPDATA%/ATHENA-Olympus。Review-401.zip 的 SHA-256 为 bc1e31321144824aafb96b09129fddbc3953bd16b3f033edb06a144c142e676a。Review-KI.zip 共 292 项，SHA-256 为 da24ed38f9f025bfd98807d01ef32ae5d5d45c917e15cbd29cb0a2f23728ea93。两个包均含教师材料，仅供本地审阅。
