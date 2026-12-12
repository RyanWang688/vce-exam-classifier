# CONVERGENCE · ATHENA 首次联合架构审查

2026-12-13 · 研究环境 · Production HOLD

## 范围和版本

ATHENA 起点 f62cdbc172c8cf1b264ed332f73209a2db6be5d1。出版与三方探针 9a58b2e6b48e43f6b8bacff05e7f4b4955c21176，教师入口 847c8dd4abd68b547412e1333861e5c2b919c36e。冻结 TITAN 8728113afb3d95c6273ef3c46a8380ba3f540e8a，冻结 NEXUS 44367ad1d3711cd0e164f1b3ff8f007f0184808e。运行期间 main 到达 25a6549f664bdb2c0cf75cdfb58bfb8a180de21d。git diff 证实新提交只涉及审查、规范及探针，未更改本轮使用的 index.html、corpus-try.js、两个 Python 导出工具及 contracts。未变基、合并、创建集成分支或修改上游。提议由指定协调者独立登记依赖、签发及隔离运行，研发分支继续各自维护。

职责划分为 TITAN 恢复可见证据，NEXUS 负责数学解释与验证，ATHENA 负责教学目的、创作、评分与出版。ATHENA 保留局部曲线回读、学生可见面积复算和 SymPy 对照以发现共因失效。通用字符识别、通用求解和证明继续复用上游。局部开发验证结果不能提升整题准入。

## 实际边界与兼容性

| 生产者与文件 | 消费情况与限制 |
|---|---|
| CC1 access.project | 只以 ATHENA 核验 36 份，实际读入并研究 36 份。没有代测另两个客户端。共用 Windows 账户无法提供敌对隔离。 |
| TITAN bank v2 及运行来源 | 原有 pie/src/vce_pie/oracle/corpus.py 的 Atlas106 历史钉版保留。旧 study.py 的 base74 来源标签不能用于新产物。未读取运行缓存。新探针用固定提交网页及其内存 state.questions，通过临时桥接保存 crop_regions 和已知文件元数据，未声称为正式银行发布。 |
| TITAN question-record/v1 + Formula v1.2 | 运行 tools/corpus/export_contract.py --minor 2。v1 基础 schema 未要求扩展字段，ATHENA 单独检查版本、完整文档 SHA、题号和出现锚点。v1.2 已可导出身份及变更事件，原始字形仍 unavailable。对应 TITAN 审查中未完成的部分。 |
| TITAN evidence-slice/v1 | main 的 contracts/evidence-slice.v1.schema.json 在 ATHENA 基线缺失。可用完整文档 SHA 与 record_id 连接。其 dataset.set、slice.parser_commit、latex 与 question-record 的 dataset、parser.commit、latex_extracted 须逐项适配。事件没有强制 set 与 record_id，须从经验证的父记录绑定。没有读取真实切片或宣称兼容。 |
| NEXUS mie/data/claude_contract.py | 实调 ingest_claude_bank_export、apply_contract_v12_events，SQLite 回读。入口对未知 set 有 dev 默认路径，ATHENA 在转发前严格限定 dev。不得把可解析、可检索、可生成合并成一个标志。 |
| NEXUS mie/math_semantic/ir.py | CanonicalMathIR、MathASTNode、QuantitySpec 提供语义、假设、定义域和单位。结构哈希仅作语义索引，不能作为原页身份。未验证 Typst 源码直接导入或单位无损往返。 |
| ATHENA 输出 | 本地 compose、教师 /methods、印刷 PDF、可编辑源稿、review.json。供上游消费的是学生可见页面。没有新发布的跨引擎 API。prometheus/nexus.py 的 athena-student-document-v1 仍为本地文本适配器，不接受二维文档。 |
| NEXUS generation/independent_solver.py | verify_question 读 CanonicalQuestion.answers，含 ans_ok = bool(q.answers) 及按答案值检查。仅适合带答案核验。未调用其充当盲解器。正式整题独立验证 0/10 BLOCKED。 |

**回应 T-A1**　pie/tools/verify.py 从指定 Git 对象归档 engine/src/mie 到临时根，设置 ATHENA_STRICT_MIE 及 ATHENA_MIE_SOURCE。实际追踪 mie.__file__ 与 mie.data.claude_contract.__file__ 均在该次归档下，探针会拒绝导入路径漂移。普通手动 Python 入口没有全局钉版保障。教师工作台此次排版无 MIE 依赖。运行环境与 Git 源码钉版分别记录。

## 实测闭环与失败

1. 固定学生 PDF 的 SHA-256。pie/tools/titan_roundtrip.cjs 仅允许这两份原创候选或明确控制组，Playwright 的临时浏览器上下文拦截请求，只回送固定网页、必要本地脚本和当前学生卷，其余拒绝。TITAN 原始 corpus-try.js 使用内存驱动。未提供标题之外的作者信息、答案、生成种子或 IR。未使用在线识别。
2. 保持其余版面一致，分值 10 pt 时题数及总分已正确，小问 0/45。12 pt 时 45/45 与逐项核对一致。原版把边栏文字放入上标。两版均为 8+25 题、40+80 分。此结果仅针对本次两个原创文档。
3. pie/tools/convergence.py 使用合成清单和外部临时 SQLite，未修改 Split v4。TITAN 导出 33 条、185 个出现，NEXUS 保留 185 个不同 occurrence_id，182 个 semantic_parse_ok。33 条均 archive，未检索、未准入。人工排查发现 Exam 1 第 7 题分段结构分裂，Exam 2 A16 根式中的分数被拆散，A13 函数定义的语义解析也未通过。正式抽取召回率未知，185 由抽取器计数，不能作为全卷应有公式分母。
4. 另建故障快照，替换一处常数，移除题首两个表达式。原假设只发生一次 corrected，实测三次 corrected 和两次 withdrawn。两条后续公式占用了靠前的序号。五次真实 exporter 事件经 ATHENA 校验再交 MIE，五次应用，三处 stale，两处 revoked，重读两题确认禁用生成。没有活跃检索索引，index_invalidated_count 为 0。ATHENA 内存依赖图失效节点为两题、该卷 proof 占位节点、该卷版次、合订包，第二卷保留。未发生真实历史题撤销，也没有生成独立证明。
5. 生产需要完整 SHA、解析提交、锚点、指纹及 scorer_version 同时匹配，题级再绑定条件版本、教学目标、排版源哈希、PDF 哈希及证明版本。lineage.py 只实现冻结快照内依赖失效。跨快照重放、签名、事件排序、持久化及主动撤销已下载文件仍待协调层实现。无可信水位时停止复用。回滚应切回上一已核验软件快照，继续执行撤回清单。

## 对 TITAN 新提案的消费者回复及任务记录

- T-C2/C5 · 支持 glyph-evidence/v2 采用 PDF 用户空间 y 向上。须附页框、旋转、UserUnit、页号起点和变换版本。保留 structure_confirmed，附结构区域和审查者。规范表要求 render.page，示例只有顶层 page。请 TITAN 明确一致性。ATHENA 合成用例对缺失字段降级，最多返回 visual_review_only，绝不代替字形或提升题目。已测库撤销后即使重送旧记录也不恢复依赖。未消费真实旁路记录。
- T-C4 · 保留出现身份与内容指纹两列。建议 TITAN 为区间内公式提供稳定框及前后继，重排时标明锚点不可靠。当前按题保守失效，无法定位字形所属题时整卷失效。
- A-T1 · TITAN 请用本报告的固定学生卷复现分值上标、分段、根式及 A13 定义恢复，返回原页区域与歧义，保留公式内容断裂的失败样本。独立验证前禁止共享教师稿。核验忠实度时协调层应先冻结感知结果，随后与作者版本作差。
- A-N1 · NEXUS 请提供仅接收匿名学生图页和公开条件的入口，隔离检索并先冻结推理、单位、定义域、反例、不确定性和弃权。协调者在冻结后独立比对。缺题、未解分支或无法确认条件须弃权。
- A-I1 · 建议独立协调者投递签名、单调编号、含上一版本摘要和撤销生效时间的只读清单。新版本并行试读，通过消费者回放后再切换。保留旧版供审计。以上为仓库任务记录，未代替对方确认或对外发信。

实测命令与版本详见 [出版报告](OPERATION_ATHENA_ORACLE_XII_VIRTUOSO_REPORT.md)。
