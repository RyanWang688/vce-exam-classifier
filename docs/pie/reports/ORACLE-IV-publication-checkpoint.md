# ORACLE IV · 旗舰题与两套研究卷

冻结协议 `fad3cc261d3e78a3f77b729be85f40d287f3d7d5`。本报告所在提交对应新自然题面、独立学生 PDF 复算以及第一批研究成品。

| 版本 | 主问题 | 分值 | 从最终学生版复算 | 学生 / 教师页数 |
|---|---:|---:|---:|---:|
| 旗舰题 | 12 | 75 | 41/41 小问 | 12 / 22 |
| Exam 1 内部研究卷 | 7 | 40 | 23/23 小问 | 8 / 12 |
| Exam 2 内部研究卷 | 28 | 80 | 51/51 小问 | 20 / 27 |

四道视觉、四道建模、两道误解驱动选择题和两道综合为旗舰题的互斥计数。两套卷各自复用部分旗舰题，彼此无相同完整题目，另含五道 Exam 1 题和 18 道 Exam 2 A 题。35 个不同主问题，47 个版次；同题跨 PDF 出现仅在复算次数计数。Exam 1 使用无技术精确解，Exam 2 A 有答题纸及 20 个单分五选一题，B 为 60 分。公式表由研究会话按 VCAA 公布件提供。 [官方规格索引](https://www.vcaa.vic.edu.au/assessment/vce/examination-specifications-past-examinations-and-examination-reports/mathematical-methods)

六份 PDF 均按研究草案发布，教师版提供手算参考、可接受替代、逐分判定、常见误解及已标明依赖的后续方法分。复视 101 页的版式缩略图并程序核对文字边界。8 个图表版次各以两种灰度栅格尺寸检查。四幅旗舰矢量图可在学生 PDF 直接高分辨率阅读，另外导出原图 PNG。尚未实测真实课堂用时和教育质量。

初次成品检查发现 Cambria 提取负号时输出不换行连字符，导致负轴值解析失败。已归一并复算。初版教师稿的长解分页超限，已增加题目续页。复审中补上独立的精确答案栏，保持学生 PDF 指纹一致。七个合法变更和七个冲突/移除输入已检查，包括只删曲线保留刻度的四次失败。相同题干配替换后的曲线从 3 改得 1，排除了仅检查文件是否存在的解释。 [反事实结果](ORACLE-IV-counterfactual-metrics.json)

验证器只使用最终学生可见材料，外部比较器才读取工作答案。开放自然语言、人类判卷与 NEXUS 未认证。全部内容仍记为 DEVELOPMENT，卷为 RESEARCH DRAFT / NOT CERTIFIED。真实历史结构原创性和生产资格保持未决。 [出版实测与文件指纹](ORACLE-IV-publication-metrics.json)

```powershell
$env:PYTHONPATH=(Resolve-Path pie/src).Path
python -B -m vce_pie.oracle.examiner_pdf <output-directory> --metrics <metrics.json>
python -B pie/tools/verify_oracle_iv.py
```

本机 Python、PyMuPDF、SymPy 和 Cambria。六份 PDF 生成与复算初轮合计约 6 秒，带精确答案栏的最终版约 12 秒，反事实约 4 秒，纸面版式渲染约 3 秒。付费调用 0，本检查点未读取 Dev 原卷。
