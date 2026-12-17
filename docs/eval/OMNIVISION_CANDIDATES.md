# OMNIVISION 候选方案登记（2026-12-17）

用户 2026-12-17 批准下载全部五个候选，每个装在独立的虚拟环境中：`D:\workshop\vce-omni\envs\<名称>`，Python 3.12。
- 权重统一放在 `D:\workshop\vce-omni\weights`（5.8 GB）。
- 环境锁文件、安装脚本、79 个权重文件的 SHA-256 存在 `D:\workshop\vce-evidence\omnivision-2026-12-17\`。

| 候选 | 版本 | 代码许可证 | 已下载模型（HF 卡片上的许可证，sha256 前 12 位） |
|---|---|---|---|
| PaddleOCR 官方管线 | paddleocr 3.8.0、paddlex 3.8.0、paddlepaddle-gpu 3.3.1 | Apache-2.0 | PP-DocLayoutV4（apache-2.0，`7d05848c1c86`）；PaddleOCR-VL-1.8（apache-2.0，`f81de9c1db9f`，与 ABSOLUTE 用的是同一份权重） |
| MinerU | 4.4.6 | MinerU Open Source License（Apache-2.0 加附加条款） | MinerU2.5-Pro-2605-1.2B Q8 GGUF（基础模型 apache-2.0，`3f3523429c88`）；PP-DocLayoutV2 ONNX（`cd540dc296ff`）；PP-OCRv6 small/tiny ONNX（这个 ONNX 仓库的卡片没写许可证，模型来自 Apache-2.0 的 Paddle） |
| Docling | 2.159.1 | MIT | docling-layout-heron（apache-2.0）；CodeFormulaV2（cdla-permissive-2.0）；TableFormer（cdla-permissive-2.0 / apache-2.0）；DocumentFigureClassifier-v2.5（mit）；RapidOCR PP-OCRv6 |
| Pix2Text | 1.1.7（另把 rapidocr 固定在 <3.10 修复导入错误） | MIT | pix2text-mfd-1.5、mfr-1.5、table-rec（mit）；layout-docyolo、cnstd PP-OCRv6 det（apache-2.0）；只用免费模型，没用付费 premium 模型 |
| UniMERNet | 0.2.3（另把 pyarrow 固定在 <17 修复 numpy 冲突） | Apache-2.0 | unimernet_small（apache-2.0，`fa54b0a8126b`，用 `weights_only` 加载，缺失键 0） |

## 安全发现与处置

1. **MinerU 4.x 默认开启遥测**，上报到 `mineru.net/metrics`。它还带有 `--remote`（mineru.net 远程解析）、DashScope 云端 LLM 辅助、Office 在线预览这些外部路径。
   - **处置**：不用 MinerU 的 CLI、文档库或服务，只调用本地 `mineru.backend.analyze.doc_analyze`。
2. **transformers 5 默认会从 Hugging Face 下载并执行"hub kernels"**。在 Docling 首次运行时，它自动下载了 `kernels-community/liger-kernels` 并尝试导入，因为缺少 triton 而失败，所以没有执行成功。
   - **处置**：已删除这些下载；所有运行一律设置 `USE_HUB_KERNELS=NO`。
3. **网络守卫** `tools/omnivision/netguard.py`：
   - 在进程内拦截一切非回环的出站连接，并设置各个模型仓库的离线标志；
   - 所有候选在真实文档上运行时都必须先导入它；
   - 冒烟测试中：Pix2Text 试图连 3 个 DNS 服务器做联网检测，全部被拦截；Docling、MinerU、UniMERNet 被拦截 0 次。
   - 局限：只覆盖本进程（Python 套接字层）。原生扩展或子进程如果自己开连接，需要另外确认。

## 冒烟测试（合成 AB1 页面，RTX 3070 Laptop 8 GB，不算评测结果）

| 候选 | 原生页 | 扫描页 | 峰值显存 | 备注 |
|---|---|---|---|---|
| PaddleOCR-VL-1.8 + PP-DocLayoutV4 | 21 s | 25 s | 6.1 GB | 首次初始化 77 s |
| MinerU 4.4.6（high） | 33 s（含初始化） | 8 s / 4 页 | 由 llama.cpp 管理 | 扫描件约 2 s/页 |
| Docling（含公式增强） | 27 s | 2 s | 1.4 GB | 扫描页上 OCR 返回空，数学成了纯文本 |
| Pix2Text（CPU；ONNX 没有 CUDA 后端） | 约 2 min | 约 2 min | — | 扫描页上有大量 `\null` 矩阵和乱码 |
| UniMERNet small（只识别公式区域） | 2.9 s | 0.8 s | 1.1 GB | 扫描公式 `e^{-4x}\leq\sqrt[3]{x}` 读对 |
