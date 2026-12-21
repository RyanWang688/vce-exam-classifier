# Corpus Access Contract · CC1

适用 RyanWang688/vce-exam-classifier。只限获准的本地研发。Production HOLD。

固定入口为 `D:\workshop\vce-central\bin\corpus.cmd`。发行版 `cc1-d7190edc0269-40731c7fc171`，根目录独立于 OneDrive、微信、Git、临时目录及虚拟环境。仓库仅含程序、哈希、规则、汇总。重新检出正确分支后在项目目录运行下列命令中与自己相符的一条。

```powershell
D:\workshop\vce-central\bin\corpus.cmd TITAN status
D:\workshop\vce-central\bin\corpus.cmd NEXUS status
D:\workshop\vce-central\bin\corpus.cmd ATHENA status
```

|客户端|工作分支|当前最大范围|
|---|---|---|
|Claude / TITAN|main|487 份 VCE Dev 文档识别候选。原始版面可能有未标明的混合内容，只用于解析研究|
|Gemini / NEXUS|feature/mathematical-intelligence-engine|32 份经过额外筛查的 VCAA Methods Dev 学生 PDF，用于非盲研究|
|Codex / ATHENA|feature/pedagogical-intelligence-engine|36 份 VCAA Methods Dev 正式卷，保留 ADR-010 原有的下游证据门禁|

将 status 换为 catalog 可获取本角色的本地文件级书目，verify 复核全部授权文件，resolve 后接完整 64 位 SHA-256 返回已校验的本地对象路径。对象无扩展名，格式见 catalog。启动器优先使用本机 uv Python 3.13，其次用 py -3。也可用任意 Python 3.11+ 执行 `python -I -B D:\workshop\vce-central\bin\access.py ATHENA status`，须使用自己的角色。用户级指令和本契约均只对该项目有效。

在本地受信任的项目进程中，按以下方式把已核验的文件读入内存。使用者按自身角色替换 ATHENA。目录与角色选择只在协调层发生。

```python
import sys
sys.path.insert(0, r"D:\workshop\vce-central\bin")
from access import project
corpus = project("ATHENA")
paper = corpus.read(corpus.ids()[0])
```

- 允许集是上限。实际使用还须服从任务、版权、冻结接口、来源质量和更严格的既有项目限制。各自独立查验身份，避免通过全库混搜、短哈希、路径、自动降级或切换角色扩大权限。
- 独立求解器只收匿名学生可见材料。禁止传入目录、SHA、来源路径、版本标签、生成提示、答案、教师稿、报告、检索上下文及作者表示。独立挑战期间关闭本语料入口和检索，由独立保管方隔离客户端并先冻结输出。本合同没有授权盲测。
- 非 Dev、报告、疑似答案、新资料及身份未决项默认拒绝。遇到混合内容、版本漂移、路径不符、缺失或误标立即停用并向维护者报告，仅报告身份和类型。禁止将受保护文件、片段、图像、内部索引或逐题结果公开或发送外部服务。
- 研发 Agent 不直接遍历 archives、objects、ledger、releases、冷备、训练目录或封存目录。禁用写入、清理、移动和覆盖。校验失败时禁止回退到历史缓存。切勿通过直接构造维护对象绕过 project。
- 入口检查仓库、分支、策略摘要、角色和内容 SHA。当前三客户端共用 Windows 账户，分支检查只防误用。文件系统不能区分同一用户启动的进程。本地原包仍归所有者，不能把本机当成对抗性独立盲测环境。
- 该版本只允许读取，发现新增或撤回必须由保管方另发不可变版本，保留原版本，必要时立即暂停受影响的研究。新资料必须经来源、答案、近重复、家族交叉及泄漏审查并获得明确准入。严禁修改 Split v4 或自动并入 Dev。

## Windows 自动化修订

Automation must use D:\workshop\vce-corpus.cmd for reliable exit codes, with the same assigned role and arguments. The original bin\corpus.cmd status is for interactive discovery only. Require valid JSON with the expected role and version. On any failure stop.

详见 [盘点、测试、保管和恢复说明](../../docs/pie/reports/CENTRAL_CORPUS_CC1.md)。
