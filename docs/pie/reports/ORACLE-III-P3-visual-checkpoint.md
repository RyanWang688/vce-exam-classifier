# ORACLE III · P3 SVG 可见材料检查点

声明式数学入口发布于 `229179bfef398bb18d9b057ca3a7a9b4d142e7d0`。本报告所在提交记录新的独立渲染验证器、反事实和导出结果。架构与验收层级见 [ADR 014](../adr/ADR-014-oracle-iii-canonical-svg.md)。

| 指标 | ORACLE II | ORACLE III |
|---|---|---|
| 规范图像 | 固定版式学生 PNG | 受限学生 SVG，另渲染 PNG |
| 新例 Level 1 | 新 SVG 未验 | 6 个不同图表 × 2 版式，共 12/12 |
| 局部数学复算 | 20 个 PNG 例 | 6 个新带图原型；两个版式答案一致 |
| 视觉必要性及反事实 | 20 对同文异图 | 5 个合法反事实或变更，含同图不同问题 |
| 失效输入 | 7 项 | 9 项 |
| 整题 Level 3 | BLOCKED | BLOCKED |

5 项合法变更分别改变净流曲线、保留图像改变目标、改变刻度和密度幅值、协调变更开闭端点、替换表格计数。早期渲染检查暴露了曲线标注重叠，以及端点覆盖轴线造成的像素误报。设计将精确采样坐标排入图下方，并把实际端点覆盖从轴线抽读中限定排除，同时直接验证端点填充。9 项拒收包括删图、冲突刻度、错单位、冲突样点、额外曲线、裁切、不可见线条、错配表格和未协调的端点变更。每项仍适用有限 SVG 协议，开放 OCR 和任意图像解析保持未验证。

```powershell
python -B pie/tools/verify_oracle_iii.py --export "$env:TEMP/oracle-iii-copies" --metrics "$env:TEMP/oracle-iii-metrics.json"
```

使用 Python 3.12、SymPy 和 PyMuPDF。12 原型、12 SVG 版式、5 项反事实及 9 项拒收同次实测见 [工程证据](ORACLE-III-modelling-metrics.json)。用时约 2.3 秒，付费调用 0。无 Dev 重解析。生产 HOLD。
