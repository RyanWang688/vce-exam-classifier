# P-III P1 · 课程索引

| 指标 | 旧基线 | P-III 实测 | 提升 | 状态 |
|---|---:|---:|---:|---|
| 可追溯微技能 | 6 | 67 | +61 | VERIFIED（开发图谱） |
| 教学关系 | 3 | 133 | +130 | PROVISIONAL（研发审查，未外部校准） |
| 官方内容段落索引 | 无冻结分母 | 284/284 | 新建 | VERIFIED（定位清单） |

官方版本为 2023–2027。以固定 SHA-256 的官方 DOCX 为底稿，按 U1、U2、U3–4 的四个 Area of Study 项和每单元 Outcomes 条目建立索引。分母是 87 个 Area of Study 段落、9 个 outcome 正文和 188 个 Key knowledge / Key skills 段落。编号来自正文段落位置与列表层级，包含官方子级和延续段落。调查任务示例、行政说明和考试规程另行查阅。公开仓库保存来源坐标、文档指纹及自主编写的教学条目。VCAA 发布条款对公开网站复制的许可独立于校内许可。 [官方课程](https://www.vcaa.vic.edu.au/curriculum/vce-curriculum/vce-study-designs/mathematical-methods/vce-mathematical-methods) · [版权条款](https://www.vcaa.vic.edu.au/footer/copyright)

这 284 项是定位记录。67 个技能仅映射部分 Area of Study 条目，原型的实际会教与会考覆盖另测。全部 133 条关系经过 ID、重复项和前置循环检查。115 条为前置，18 条为并列、递进或迁移关系。教学适切性待外部教师审阅。旧图谱保留为回归基线。

官方考试规范 v3（2025 年 3 月）的 DOCX SHA-256 为 `2bfa57f43960e5af74d452642ed077891cad923d1430d0ac0957e88262951e54`。Exam 1 阅读 15 分钟、作答 60 分钟、40 分、禁用技术与笔记，面向 Outcome 1 的所有领域。Exam 2 阅读 15 分钟、作答 120 分钟、80 分，A 部分 20 道单选题占 20 分、B 部分占 60 分，使用获准技术。 [VCAA 考试规范](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)

测试为冻结 MIE 严格验收、索引分母、技能关系和旧回归。未观察到索引重复或悬空引用。下一步接通可见条件解析和构造图。对应提交由 `git log -1 --format=%H -- docs/pie/reports/PIII-P1-curriculum-index.md` 解析。生产 HOLD。
