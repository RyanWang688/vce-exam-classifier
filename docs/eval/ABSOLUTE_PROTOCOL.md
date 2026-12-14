# OPERATION TITAN ABSOLUTE：预登记协议

本文件在**任何系统运行 AB1 留出种子 4–6、任何 Paddle 运行真实样本 E3b 之前**提交。之后的改动只追加，并写明时间先后。

## 1. 资源与许可（已核查）

| 资源 | 版本 / 哈希 | 许可 | 位置 |
|---|---|---|---|
| PaddleOCR-VL-1.8 权重 | HF `PaddlePaddle/PaddleOCR-VL-1.8` commit `104b2c073daf3dd0fa96d2f1eca46c5002f0e6f5`；`model.safetensors` sha256 `f81de9c1db9fa5efcc0e7b330ae139303293706c071bbaeea2b0e8cd21c66b61` | Apache-2.0（模型卡元数据） | `D:\workshop\vce-paddle\weights`（不进 Git） |
| 推理代码 | transformers 5.25.0 原生 `paddleocr_vl`，**不执行仓库自带代码**（无 `trust_remote_code`） | Apache-2.0 | 隔离 venv `D:\workshop\vce-paddle\.venv` |
| torch | 2.11.0+cu128 | BSD-3 | 同上 |
| pypdfium2 | 4.30.0 | Apache-2.0 / BSD-3 | 同上 |
| Typst（生成 AB1） | ATHENA 出版环境的 typst 0.14.2 | Apache-2.0 | 只读使用 |

- 只在本机 RTX 3070 Laptop（8 GB）上推理。不上传任何材料，没有付费调用。
- 用户已批准以上三项下载（权重、torch、transformers）。
- 发现：配置文件里 `use_cache=false`，整页识别会慢 27–167 倍。推理时显式设为 `use_cache=True`；它不改变贪心解码的输出，只是缓存。

## 2. 新基准 AB1

TITAN 和 Paddle 都没在它上面调过。

- 生成器：`tools/absolute/make_ab1.py`，sha256 `de019329bfff5383…`。
- 共 14 个模板：
  - 公式：带上下限的积分、条件概率、3×3 矩阵、求和、定义域与陪域、含根式的不等式、向量、绝对值分式、嵌套根式；
  - 结构：表格、选择题选项、带图题（真图位置由 Typst 自己的版面查询给出）、跨页小问、嵌套小问。
- 3 种版式：
  - `Question N` 题头（NCM + Libertinus）；
  - 只有 `N.` 编号、分值在括号里（Cambria）；
  - 双栏（NCM + Times）。
- **扫描版**：`tools/absolute/degrade.py`（sha256 `b01ca0d1…`）。
  - 每页 200 dpi 灰度，随机旋转 ±2.5°、透视、模糊、噪声、JPEG 45–75，全部记录。
  - 真图框按记录的单应矩阵映射。
  - 输出的 PDF 没有文字层。
- 材料：
  - `manifest.json` sha256 `ecedc441…`，`scans.json` sha256 `25c74c62…`；
  - 位置 `D:\workshop\vce-evidence\absolute-2026-12-15\ab1`。
- **划分**：
  - 种子 1–3 是**开发集**（共 18 份：9 原生 + 9 扫描），可以看失败、可以调 P 和 F；
  - 种子 4–6 是**留出集**（18 份），P 和 F 冻结并提交后才运行。

## 3. 评分

评分器 `tools/absolute/score_ab1.py`，sha256 `c362d7b9…`。逐题给 9 个维度，**整题 = 全部通过**：

| 维度 | 含义 |
|---|---|
| located | 按题号找到这道题 |
| formula | 规范化后包含每个参考公式 |
| text | 包含参考词组 |
| alnum | 字母数字守恒（带图题允许不含图内标注） |
| parts | 小问标号序列相同，且各小问内容正确 |
| marks | 分值正确 |
| table | 每一行的单元格按顺序出现 |
| options | 每个选项标号后面跟着它自己的公式，顺序正确 |
| figure | 有一个图在正确页，覆盖真实墨迹框 ≥95%，面积 ≤3 倍 |

- 缺失的文档或题目，所有维度都算失败；**不缩小分母**。
- 弃权不算正确。

## 4. 参赛系统

- **T**：TITAN `3ee363a`（冻结，与 HYPERION 最终相同）。原生 PDF 和扫描 PDF 都直接交给它。
- **P**：`tools/absolute/paddle_reader.py`。
  - 步骤：纠斜 → 分栏 → 几何分块 → 每块交给 PaddleOCR-VL-1.8 识别 → 图和表块 → 按单调题号组装（任何题头样式）→ 输出与 TITAN 兼容的题库 JSON，每块都带页面坐标证据。
  - 识别失败（输出退化）时逐行重读；仍不可读的标为 `[unreadable]`，不猜。
- **F**（融合与质量仲裁）：只在开发集上设计，在留出评估前冻结提交。
  - **入库判定**：两个**独立**读者（T 的原生字形或 T 的 OCR，与 P 的视觉读取）一致，并且自检通过，才自动入库；否则进隔离区并写明原因。
  - **两个读者一致不等于正确**：入库集合的正确率单独测量。

## 5. 报告的指标

对 T、P、F 分别报告：
- 原生和扫描版各自的整题正确率、9 个维度各自的通过率；
- F 的自动入库覆盖率、入库集合的整题正确率（**入库精度**）、隔离区里真错的比例（**错误召回**）；
- 耗时、显存和内存峰值。

## 6. 真实材料

只用 Split v4 Dev，不读封存集合。

- **E3a**：P 处理 19 份无输出文档里的 18 份 PDF（第 19 份是损坏的 docx）。
  - 每份的入库或隔离结果如实报告；
  - 对其中扫描件逐页看原页，抽查结果。
- **E3b**：40 道 Dev 原生 PDF 题。
  - 抽样：在运行 Paddle 之前，用种子 `absolute-real-1` 从 3ee363a 输出的 9,008 道有裁切区的题里均匀抽取。
  - 清单：`docs/eval/absolute/real-sample-e3b.json`，sha256 `28647ab0…`，只有编号。
  - 判定：对每道题，P 读该题的原页裁切区，与 T 比较；**所有**不一致的题和全部一致的题都看原页，判定谁对。
  - 这样能同时得到 T 和 P 在真实材料上的正确率，以及"不一致"作为错误检测器的精度和召回。
  - 这里是逐题原页判定，与此前的文字判定区分记录。
