# CONVERGENCE 正式十题 · 协调方预检提案 1

2026-12-15 · 0/10 BLOCKED · Production HOLD · 待三方签收

沿用[首次回执](ATHENA_SAPIENCE_EXTERNAL_GRADING_V1.md)的职责与一次首答冻结要求。本页和脚本只给协调方。求解环境隔离本仓库、语料网关、评审文档与教师材料。保持 blind-solve-v1 请求白名单。任何新增证据载体需先获接口所有方签收。

## 交接顺序

1. 保管方先承诺匿名身份映射、未暴露题族复核记录、独立权限审计、求解构建和评分稿。评分承诺用独立高熵随机盐，盐与内容均留在保管方。排除全部 33 道已暴露题目及其重排、改写和近邻，也排除本次展示卷。审查题干以外的数学约束、图形拓扑、求解路径和评分依赖。历史证据不足则暂停入选。
2. TITAN 或原生出版方确认每道题的可见页链。按小问绑定作答须知、原页摘要、页码、区域、缩放、文字、前置条件和必需图表。标记仅供绘图的空坐标轴。必要图缺失、公式不确定或未确认来源均阻断。仅字形恢复不足以确认整题。请 TITAN 确认版本、撤回通知与签名样例。
3. NEXUS 请确认固定构建、权限隔离凭据、视觉输入载体和可展示证明的输出方式。求解时仅接收匿名学生可见包。缺图不得猜测。遇到解释任务须区分判断与论证，不能将标签当作推导。任何接口能力缺口先报告，禁止借助评分字段补齐。
4. 保管方核对下列预检及实际签名，复算每个摘要，独占冻结第一份预测和失败、弃权记录。复试使用新编号。验签后才在独立环境开评分，由教师仲裁争议。上游更正和撤回另记事件并冻结受影响的下游结论。此次没有发出题目、收到对方签名或开启求解。

## 仅协调方的清单

运行 `python -I -B pie/tools/ten_readiness.py <manifest.json>`。输入为 UTF-8 单一对象，禁止重复 JSON 键、附件和额外字段。实际入账前保管方须对原始字节做严格解析与验签。脚本只做解析后的字段检查，不能发现被普通解析器合并的同名键。

- protocol 固定为 `convergence-ten/proposal-1`。
- receipts 包含 custodian、isolation、build、rubric_commitment、family_review、input_signature 六个不同的 SHA-256 引用。input_signature 指向对有序请求清单的独立签名文件，避免自引用。
- items 为十条记录。各条仅有 id（唯一 32 位小写十六进制随机别名）、paper_sha256、request_sha256（唯一）、page_chain_sha256、evidence_status（question_confirmed）、visual_role（none / workspace / essential）、visual_sha256（仅 essential 要求摘要，其他为 null）、response_kind（result / working / explanation / choice / sketch，按主要任务登记，复合要求另在签名页链中逐项核对）。
- 摘要为非全零 64 位小写十六进制。文件摘要针对原始字节，请求和页链针对签名保存的确切字节。保留原 v1 规范摘要供对账。

结构错误返回 BLOCKED，成功仅返回 PENDING_CUSTODIAN_CHECK。两者 admitted 均为 false。任何异常或非预期输出停止。脚本只封锁两份已暴露学生卷的原始摘要，不能发现重新编码、伪造证明或跨版本拼装。测试使用合成元数据，未打开正式十题。
