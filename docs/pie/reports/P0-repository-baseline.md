# P0 · 仓库基线与独立分支

旧基线为远端 `896d30c`，树中有 0 个 PIE 文件。实测核对 2/2 个上游工作树及 2/2 个远端分支。识别到 1 笔本地独有 Claude 提交，Gemini 差异为 0。研发交付增加独立分支及上下文、ADR、路线图和度量档案。教学能力尚无量化增量。

检查包括精确 SHA、分叉计数、工作区状态、仓库范围和 `git diff --cached --check`。现有测试记录作为上游证据，PIE 本阶段仅有文档。NEXUS 在已核对 Git 历史中未出现。生产 HOLD。

对应 Git 提交为引入本报告的提交（`git log -1 --format=%H -- docs/pie/reports/P0-repository-baseline.md`）。下一阶段恢复命令 `git status --short --branch`，随后执行 Methods 课程与教学 IR 冒烟测试。
