# 扫描识别方案 OMNIVISION v1：存档与恢复

2026-12-23 用户决定暂不使用本机模型，删除本地的环境和权重，把方案记录在这里，以后随时可以恢复。
Production Status 仍是 **HOLD**。

## 方案是什么

只处理**扫描件 PDF**。自带文字的 PDF 和 Word 由网站版直接读取，不需要它。

1. MinerU 4.4.6 和 PaddleOCR-VL-1.8 各自独立读一遍整卷。
2. UniMERNet-small 单独复读每一条独立公式。
3. 两个读者不一致的区域，由 Pix2Text 再读一次，只用来判断哪一边对。
4. `omni_fuse.py` 按题号切题、核对墨迹；全部一致才标 `accept`，否则标 `quarantine`，等人核对。

RV1-val 成绩（19 份扫描卷、53 题，参考答案由 Claude 裁定，不是人工金标准）：

- 整题一致 48/53（90.6%）。
- 自动接收 42 题，其中 2 题有静默错误，所以预登记判定是“未突破”。**`accept` 的题也要核对后才能入库。**

详见 `docs/eval/OMNIVISION_RV1VAL_REPORT.md`、`OMNIVISION_CHARTER.md`、`OMNIVISION_CANDIDATES.md`（含许可证）。

## 恢复

需要：Windows、NVIDIA 显卡（原机是 RTX 3070 Laptop 8 GB）、[uv](https://docs.astral.sh/uv/)（原用 0.13.9）、约 32 GB 空间，另加约 11 GB 下载缓存。不需要付费，也不需要任何账号或密钥。

在本仓库根目录运行：

```powershell
uv run --no-project --python 3.12 python tools/omnivision/restore/restore.py
```

- 默认装回 `D:\workshop\vce-omni` 和 `D:\workshop\vce-paddle`，现有代码不用改路径。放到别处用 `--root`。
- 中断后重跑同一条命令即可，已完成的部分会跳过。最后显示 `ALL OK` 才算成功。
- `--check` 只核对，不下载。
- 装好后可以删除 `vce-omni\uv-cache`。

## 使用

```powershell
uv run --no-project --python 3.12 python tools/omnivision/restore/run_scans.py --pdfs <扫描卷文件夹> --out <结果文件夹>
```

结果在 `<结果文件夹>\bank`，每份卷一个 JSON。识别过程断网运行（`netguard.py`）。试卷和结果都是受保护内容，两个文件夹都不要放进任何仓库。

## 这里存了什么

| 文件 | 内容 |
|---|---|
| `*.lock` | 6 个 Python 环境的全部软件包和精确版本（Python 3.12.16） |
| `models.json` | 每个模型文件的下载地址（固定到具体版本）、大小、SHA-256 |
| `restore.py` | 重装环境、下载模型、逐个核对哈希、检查每个环境能否导入 |
| `run_scans.py` | 按 RV1-val 的步骤识别一个文件夹里的扫描卷 |

`models.json` 里标 `derived` 的两个文件由 MinerU 首次运行时自动生成，不用下载。

## 风险

模型和软件包本身没有存进仓库（约 30 GB，GitHub 放不下），恢复时要从 Hugging Face、ModelScope、PyPI、PyTorch、Paddle 下载。
如果其中某个来源以后下架，对应文件就恢复不了。风险最大的是 MinerU 的 GGUF 权重：它在个人账号 `jinzhenj` 名下，是 MinerU 4.4.6 程序内置的默认来源。哈希不符时脚本会报错停止，不会悄悄换成别的文件。

## 恢复演练（2026-12-23，删除之前）

- 在全新的空文件夹、全新的下载缓存里运行 `restore.py`：134 个模型文件哈希全部一致，6 个环境的软件包全部一致。首次下载安装约 12 分钟，占 36 GB。
- 用原环境和重装的环境各识别同一份两页合成测试页：题库输出、公式、第三读者结果逐字节一致。测试页没有独立公式，所以 UniMERNet 另外用两个公式裁图对比，结果也一致；ABSOLUTE 的 PaddleOCR-VL 整页读取结果也一致。
- 演练查出 2026-12-17 的版本清单漏了三项后来补装的包（pix2text 的 `pypdfium2`、`onnxruntime-gpu`，ABSOLUTE 的 `pypdfium2`）。这里的 `*.lock` 已补全，请以这里的为准，不要用 `vce-evidence` 或 `tools/absolute/requirements-paddle.lock` 的旧清单。
- 演练没有重跑 19 份真实扫描卷的评测。

## 网站现在用的扫描方案（与上面无关，继续使用）

网页版在浏览器里用 Tesseract.js 5.1.1 识别没有文字的页面，切题和分类用本仓库 `index.html` 里的规则；东学管理端「试卷题库」用的是它的导入副本，不含 AI。删除本机模型不影响网站。

## 仍留在本机的

`D:\workshop\vce-omni` 里的评测输出、日志、测试输入和运行脚本，以及 `D:\workshop\vce-paddle` 的缓存，都是证据，不删除、不入库。

## 模型备份（下载来源失效时用）

2026-12-23 删除 D 盘副本后，移动硬盘 `I:\workshop\vce-omni\weights` 仍留有完整的 116 个模型文件（5.8 GB），已用 `models.json` 逐个核对 SHA-256。
恢复前先把这个文件夹复制到 `D:\workshop\vce-omni\weights`，`restore.py` 会跳过哈希一致的文件，只下载其余部分。软件包没有备份，仍需联网下载。
