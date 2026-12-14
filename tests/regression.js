/*
 * 回归检查：算法模式修过的问题都写在这里，以后改代码时一起复查，防止同类问题再出现。
 *
 * 用法：
 * 1. 运行 tests/fetch-papers.ps1，把公开试卷下载到 tmp-fixtures/（已被 .gitignore 忽略）。
 *    校内卷和本地卷自己复制进去，文件名见下方 CASES。
 * 2. 用本地服务器打开页面，比如 python -m http.server 8000。
 * 3. 在浏览器控制台运行：
 *      const s = document.createElement('script'); s.src = '/tests/regression.js'; document.head.append(s);
 *    结果打印在控制台，也保存在 window.regressionReport。
 *
 * 发现新问题时，先在这里加一条能复现它的检查，再改代码。
 * 只写公式片段和分值，不要把试卷原文写进来，这个仓库是公开的。
 */
(() => {
  const norm = (text) => text.replace(/\\displaystyle|\\left|\\right|\s/g, '');
  const allText = (q) => norm([q.text, ...q.sub_parts.map((p) => p.text)].join(' '));
  // 稳定定位：同一份卷子里题号可能重复（附页、多个 Section、同页两道同号题）。
  // check 里可加 page（起始页）、occ（同号题按出现顺序的第几个，从 1 开始）、at（题干里必须有的一小段，作来源锚点）。
  // 有多道候选又没给这些信息时，返回 ambiguous，不再默默取第一个。
  const locate = (list, check) => {
    let hits = list.filter((q) => String(q.question_number) === String(check.n) && (!check.s || (q.section || '').endsWith(check.s)));
    if (check.page !== undefined) hits = hits.filter((q) => q.page === check.page);
    if (check.at) hits = hits.filter((q) => allText(q).includes(norm(check.at)));
    if (check.occ !== undefined) return { q: hits[check.occ - 1], count: hits.length };
    return { q: hits.length === 1 ? hits[0] : undefined, count: hits.length };
  };

  // total：题数和总分。scored：所有带分值的小问数。其余按题检查：
  // has 必须出现的公式，lacks 不能出现的内容，topic 主知识点，parts 小问分值分布。
  const CASES = [
    {
      file: 'mocksac.pdf', note: '浏览器打印：∫、√、括号是描边线条，斜体靠剪切',
      total: [11, 60], flagged: 0,
      checks: [
        { n: 1, has: ['\\sqrt{2}-\\sqrt{3}'], lacks: ['\\overline'] },
        { n: 4, has: ['(3-\\sqrt{3}i)^{3}'] },
        { n: 5, has: ['P(z)=z^{3}+4-4\\sqrt{3}i'] },
        { n: 6, has: ['\\int_{0}^{\\pi}x\\cos'] },
        { n: 11, has: ['\\theta_{1}=\\arctan', 'u_{n}=\\arctan', '\\sum_{1}^{\\infty}(u_{n}-u_{n+1})'], lacks: ['\\_^{'] },
      ],
    },
    {
      file: '2025SM2.pdf', note: '|z| 是画出来的竖线；分数夹在两行之间；复数和大题分类',
      total: [26, 80], scoredB: 44, figures: 5,
      checks: [
        { s: 'A', n: 5, topic: 'Complex numbers' },
        { s: 'A', n: 6, topic: 'Complex numbers', has: ['|z|=1'] },
        { s: 'A', n: 10, has: ['a>0', '\\frac{\\pi(4\\pi+3\\sqrt{3})}{8}'] },
        { s: 'A', n: 14, has: ['=|\\underset{\\sim}{\\mathrm{a}}\\times\\underset{\\sim}{\\mathrm{b}}|'] },
        { s: 'B', n: 6, topic: 'Hypothesis testing for a population mean', parts: { 'Distribution of the sample mean': 2, 'Confidence intervals for the population mean': 3, 'Hypothesis testing for a population mean': 5 } },
      ],
    },
    {
      file: '2025MM2.pdf', note: 'Symbol 按页重新编号；π 是剪切斜体；√ 是填充多边形',
      total: [24, 80],
      checks: [
        { s: 'A', n: 4, has: ['k=\\frac{3}{2}'] },
        { s: 'A', n: 14, has: ['\\begin{cases}', '\\frac{1}{\\sqrt{2}}'] },
        { s: 'A', n: 19, has: ['\\sqrt{2}-2'] },
        // 第 51 轮验收 H051：同一行两个积分，右边的 ∫_1^3 不能丢上下限。
        { s: 'A', n: 17, has: ['>\\int_{1}^{3}f(x)dx'] },
      ],
    },
    {
      file: '2025GM2.pdf', note: '方括号是 L 形多边形；= 是两条细线；矩阵带行列标签；有边框的表格',
      total: [18, 60],
      checks: [
        { n: 11, has: ['C=\\begin{bmatrix}8\\\\8\\\\20\\end{bmatrix}', 'E=\\overset'] },
      ],
    },
    { file: '2024MM1-w.pdf', note: '扫描件：封面勘误 “Question 6, ...” 不是题；页码被 OCR 读坏的页眉要去掉', total: [8, 40], checks: [{ n: 2, lacks: ['Examination'] }, { n: 4, lacks: ['Examination'] }, { n: 6, lacks: ['Examination'] }] },
    { file: '2023genmath1-w.pdf', note: '多题共用材料要进每道相关题；页面有灰色细框', total: [40, 40], checks: [{ n: 8, has: ['Use the following information to answer Questions 7 and 8'], topic: 'Investigating and modelling linear associations' }] },
    { file: '2024GeneralMaths1-w.pdf', note: '扫描件：结束标记读坏，最后一题不能带上版权行和公式表', scan: true, total: [40, 40], checks: [{ n: 40, lacks: ['Formula', 'Victorian'] }] },
    { file: '2025MM1.pdf', note: '空白页提示 “This page is blank.” 不能进上一题的裁图', total: [9, 40], checks: [{ n: 8, lacks: ['This page is blank'] }] },
    { file: '2023genmath2-w.pdf', note: '大写续页提示 “CONTINUES OVER PAGE” 不能进裁图', total: [14, 60], checks: [{ n: 11, lacks: ['CONTINUES OVER PAGE'] }, { n: 13, lacks: ['CONTINUES OVER PAGE'] }] },
    { file: '2023specmath1-w.pdf', note: '波浪号向量、AB 箭头、导数点', total: [10, 40], checks: [{ n: 9, has: ['\\overrightarrow{AB}', '\\underset{\\sim}{\\mathrm{i}}'] }, { n: 10, has: ['\\dot{\\underset{\\sim}{\\mathrm{r}}}'] }] },
    { file: '2023MM2-w.pdf', note: 'π、括号、逗号是轮廓图形；小问 i、j 接在 h 后面；lim 下方条件', total: [25, 80], checks: [{ s: 'B', n: 3, has: ['\\lim_{x\\to-\\infty}'] }] },
    { file: '2024MM2-nht-w.pdf', note: '相邻选项的括号不能连成矩阵', total: [25, 80], checks: [{ s: 'A', n: 20, lacks: ['\\begin{bmatrix}'] }] },
    { file: 'AURORA2.pdf', note: 'LaTeX 排版、Part 大题', total: [4, 60], checks: [{ n: 'A', has: ['\\begin{cases}', '\\mathbb{R}'] }] },
    { file: 'AURORA1.pdf', note: 'Part A | 标题、(a) 小问、[2] 分值', total: [4, 60], checks: [] },
    { file: 'mocksac.docx', note: 'Word 公式结构', total: [11, 60], checks: [{ n: 6, has: ['\\int_{0}^{\\pi}'] }, { n: 11, has: ['{\\theta}_{1}'] }] },
    // 下面几份来自本地训练语料（tmp-fixtures/corpus 指向语料目录，不进仓库），只核对题数和总分。
    { file: 'MAV/2007 MAV Exam 1.pdf', corpus: true, note: '“3marks” 没有空格；“1 + 3 + 1 = 5 marks” 是小问分值之和，不能再加一遍', total: [8, 40], checks: [] },
    { file: 'NEAP/2011 NEAP Exam 2.pdf', corpus: true, note: '题末 “Total 16 marks” 是整题总分，不能算进最后一问', total: [26, 80], checks: [] },
    { file: 'TSFX/2009 TSFX Exam 2.pdf', corpus: true, note: '答案装订在同一文件里，题号重来一遍不能算新题；“Total = 12 marks”', total: [26, 80], checks: [] },
    { file: 'MAV/2010 MAV Exam 2.pdf', corpus: true, note: '续页页眉 “SECTION 2 (Cont’d)” 不是新的 Section', total: [26, 80], checks: [] },
    { file: 'MAV/2008 MAV Exam 1.pdf', corpus: true, note: '正文字体缺编码表，分值里的数字要按字形认', total: [9, 40], checks: [] },
    { file: 'MAV/2003 MAV Exam 1.pdf', corpus: true, note: '选项整行在公式里（“\(A b>0\)”）也要认成选项', total: [32, 50], checks: [] },
    { file: 'MAV/2018 MAV Exam 2.pdf', corpus: true, note: '选项里的 “577 marks” 不是分值', total: [24, 80], checks: [] },
    { file: 'QAT/2016-qats-exam-2.pdf', corpus: true, note: '答案部分的 Section 写法和题目部分不同，题号重来一遍也要认出是答案', total: [25, 80], checks: [] },
    { file: 'QAT/2026-MME-VIC-U34-NA-EX2-QATS.docx', corpus: true, note: 'Word 卷后附答案只重复了 B 区（选择题答案在表格里）：题号和每题分值与 B 区一一对应，不算新题', total: [25, 80], checks: [] },
    { file: '2026/2026 QATS/2026-MSP-VIC-U34-NA-EX2-QATS.docx', corpus: true, note: '同上，专业数学', total: [26, 80], checks: [] },
    { file: 'Kilbaha/2010 Kilbaha Exam 1.pdf', corpus: true, note: '题下直接是 i、ii、iii（没有 a、b）：i 不是字母小问；“2 + 1 = 3 marks” 分给 i、ii', total: [11, 40], checks: [
      { n: 3, labels: ['i', 'ii'], marks: [2, 1] },
      { n: 5, labels: ['i', 'ii', 'iii'], marks: [2, 2, 2] },
      { n: 6, labels: ['i', 'ii'], marks: [1, 3] },
    ] },
    { file: 'Kilbaha/2016 Kilbaha Exam 1.pdf', corpus: true, note: '同上；分值只写在题号行时小问不分分值', total: [10, 40], checks: [
      { n: 2, labels: ['i', 'ii'], marks: [null, null] },
    ] },
    { file: 'NEAP/2006 NEAP Exam 2.pdf', corpus: true, note: '公式表插在 Q1 中间：公式表之后的 d 小问和 Total 仍属于 Q1；正文 “Sections of the waterslide” 不是 Section 标题', total: [26, 80], checks: [
      { s: '2', n: 1, labels: ['a', 'a.i', 'a.ii', 'b', 'c', 'd'] },
      { s: '2', n: 3 },
      { s: '2', n: 4 },
    ] },
    { file: '2026 - Methods Exam 1.pdf', corpus: true, note: '文字层里下一问的 “1 mark” 排在该小问文字之前：不能覆盖上一问已有的分值，要留给下一问', total: [8, 40], checks: [
      { n: 1, labels: ['a', 'b'], marks: [2, 1] },
      // known：c 的分值印在 c 题文字上方 39px，不在同一行；没有版面证据时不猜，留空并标记分值不一致。
      // 正确答案仍是 2，要靠按整卷版面习惯归属分值（待做），这一项只报告，不算新的退化。
      { n: 2, labels: ['a', 'b', 'c'], marks: [1, 2, 2], known: true },
    ] },
    { file: 'MAV/2000 MAV Exam 1.pdf', corpus: true, note: '积分上下限叠在小积分号的正上方和正下方，要配给对应的积分号（第 46 轮，无警告样本发现；总分未按原卷核实，不查）', checks: [
      { s: 'A', n: 11, has: ['\\int_{0}^{2}', '\\int_{1}^{2}'], lacks: ['\\int_{2}^{2}', '\\int_{1}^{0}'] },
    ] },
    { file: 'TSSM/2007 TSSM Exam 2.pdf', corpus: true, note: '同上；下限是负数时负号不能和下限分开', total: [26, 80], checks: [
      { s: '1', n: 22, has: ['\\int_{-3}^{1}', '\\int_{1}^{5}', '\\int_{-3}^{5}'], lacks: ['\\int_{3}^{1}'] },
    ] },
    { file: '2019/NEAP/2019-neap-exam-2.pdf', corpus: true, note: '积分号右边被积函数的指数（x²、u^{3/2}）不是积分上限，也不能丢掉（第 48 轮，积分修复差异核对发现：3 被丢失）', total: [26, 80], checks: [
      // ADR-002 之后：破折号分数线和斜线根号都还原了（1/6、√u、√(2x³+1)），3 也没有丢。
      { s: 'A', n: 7, has: ['\\int x^{2}\\sqrt{2x^{3}+1}', '\\frac{1}{6}\\int \\sqrt{u}du', '\\frac{3}{2}'], lacks: ['\\int^{2}', '\\int^{3', '\\int^{-', '3--'] },
      // 第 50-B 轮 P1：选项 E 上方的指数 3/2 挂到 u 上（原来单独成一行）。
      { s: 'A', n: 7, has: ['6\\int u^{\\frac{3}{2}}'] },
    ] },
    { file: '2005/[Specialist] 2005 MAV Exam 2.pdf', corpus: true, note: '小积分号正上方的分数上限 ¼ 和被积函数的 3 横向几乎对齐：完全在积分号上方的小字仍是上限（第 48 轮，积分修复后的回退）', checks: [
      { n: 2, has: ['\\int_{0}^{1'] },
    ] },
    // ADR-002（统一空间模型）的底线用例：来自第 48 轮 112 题原文审查（F 编号），对照原卷页面写出。只作为必须通过的底线，不作为成绩。
    { file: '2020/MAV/2020-mav-exam-2.pdf', corpus: true, note: 'F050：选项 B 的积分上限 π/4 不能被旁边的根号拿去当根指数', checks: [
      { s: 'A', n: 8, has: ['\\int_{0}^{\\frac{\\pi }{4}}\\sqrt{8'], lacks: ['\\sqrt[\\frac'] },
      // TITAN P1：OA⃗ 的箭头轮廓只画了右边一段，杆的其余部分是几段细横线；箭头要接上这些横线、盖住整个 OA，
      // 不能变成 O 上的上划线 + A 上的箭头。O 本身认不出时留 �（它仍在箭头里）。
      { s: 'A', n: 13, has: ['\\overrightarrow{�A}=-2\\underset{\\sim}{i}', '\\overrightarrow{�C}=2\\underset{\\sim}{i}'], lacks: ['\\overline{�}'] },
    ] },
    // TITAN P1：公式外面画了一个框（被当成图），框里的箭头轮廓不能因为“在图里”被丢掉，杆也不能变成上划线。
    { file: '2001/[Specialist] 2001 MAV Exam 1.pdf', corpus: true, note: 'TITAN P1：框里的向量箭头', checks: [
      { s: 'A', n: 1, has: ['\\overrightarrow{OA}=2', '\\overrightarrow{OB}=3', '\\overrightarrow{AB}'], lacks: ['\\overline{OA}', '\\overline{OB}'] },
    ] },
    { file: '2024/2024SM2-nht-w.pdf', corpus: true, note: 'F088：选项 A 的下标 n−1 不能被题干积分吸成下限', checks: [
      { s: 'A', n: 11, has: ['I_{n-1}'], lacks: ['\\int_{1\\ n-1}'] },
    ] },
    { file: '2017/MAV/Trial Exam 2 - 2017 Specialist Mathematics - Exam.pdf', corpus: true, note: 'F108：选项 A 的 3√7/16 不能被吸进题干的分母', checks: [
      { s: 'A', n: 4, has: ['\\frac{4\\sqrt{7}}{7}'], lacks: ['\\frac{3\\frac'] },
    ] },
    { file: '2016/NEAP/2016 MAS NEAP Trial Exam 2.pdf', corpus: true, note: 'F092：分数线是破折号字形（dT ------ dt），要还原成分数', checks: [
      { s: 'A', n: 13, has: ['\\frac{dT}{dt}'], lacks: ['------'] },
    ] },
    { file: 'NEAP/2017 NEAP Exam 2.pdf', corpus: true, note: 'F064：区间 (a/25, b/25) 的分数线是破折号字形，不能变成二项式', checks: [
      { s: 'B', n: 3, has: ['\\frac{a}{25}'], lacks: ['\\binom'] },
    ] },
    { file: 'Elite/2019 Maths Methods 3 _ 4 (version 1)/2019 Methods 3 & 4 v1 Exam 2.pdf', corpus: true, note: 'F044：根号不能读两次（√x 不是 √√x）', checks: [
      { s: 'A', n: 10, lacks: ['\\sqrt{\\sqrt'] },
    ] },
    { file: 'TSFX/2005-tsfx-exam-1.pdf', corpus: true, note: 'F070：根号横线不能读成共轭横线（1/(2√a)）', checks: [
      { s: 'A', n: 13, has: ['2\\sqrt{a}'], lacks: ['\\overline{a}'] },
    ] },
    { file: 'MAV/2024-mav-units-3-4-exam-2.pdf', corpus: true, note: 'F045：1/√(18π) 的根号不能丢', checks: [
      { s: 'A', n: 19, has: ['\\sqrt{18\\pi'] },
    ] },
    { file: '2013/NEAP/MAS34 Exam 1.pdf', corpus: true, note: 'ADR-002 回退核对：积分下限的破折号分数线不能把上一行的 “(4 marks)” 的括号、上限和积分号收进分子', total: [10, 40], checks: [
      { n: 4, has: ['\\frac{\\sin (x)}{1-\\cos (x)}dx=\\frac{1}{2}'] },
      // known：下限 π/2 的破折号分数线压在积分号下方，还没还原（会触发“可能有没认出来的分数”）。
      { n: 4, has: ['\\int_{\\frac{\\pi }{2}}^{k}'], known: true },
    ] },
    // 字体解码（ADR-002 验收审查 G 编号，第 49 轮）：Word 导出的 Cambria 公式字体常带错误的 Unicode 表，
    // 不能把错误的字符（埃塞俄比亚文、N'Ko、泰米尔文）当成结果；符号字体里的字母要按字形认。
    { file: 'Engage/2016-engage-a-exam-2.pdf', corpus: true, note: 'G011：log 的 o 和大括号不能变成埃塞俄比亚文字母', checks: [
      { s: 'A', n: 1, has: ['f(x)=2\\log _{e}(\\frac{x}{2}-1)', '(\\frac{1}{2},\\infty )'], lacks: ['ቀ', 'ቁ', '݋', 'l݋g'] },
    ] },
    // knownParse：Q2 的积分被积函数被吸进下限（另一个问题，二维归属，待做）。
    { file: 'QAT/2015 QAT Exam 1.pdf', corpus: true, knownParse: ['2'], note: 'G030：Cambria Math 里斜体 log 的 o 不能丢（o 和 omicron 形状相同）；认不出的小号字形不能当空格吞掉', checks: [
      { n: 4, has: ['\\log _{5}(x-2)=\\log _{25}(x)'], lacks: ['l\\ g', '\\frac{og}{og'] },
      // known：log_e b / log_e a 里的小号 l、e、b 形状有歧义，现在是 � 并报警，还没认出来。
      { n: 4, has: ['\\frac{\\log _{e}b}{\\log _{e}a}'], known: true },
    ] },
    { file: 'TSSM/2024-tssm-units-3-4-exam-1.pdf', corpus: true, glyphAlternatives: true, note: 'G055：同上，x log_e(x) 的 o 不能丢；o 和 omicron 形状相同，证据里要留下 omicron 这个候选', checks: [
      { n: 5, has: ['2x\\log _{e}(x)+x', '\\int_{1}^{e}x\\log _{e}(x)dx'], lacks: ['l\\ g'] },
    ] },
    { file: 'TSSM/2011 TSSM Exam 2.pdf', corpus: true, note: 'G105：k ∈ Z 的 ∈ 和分子里的小号 k 不能变成 N\'Ko / 泰米尔文字符', checks: [
      { s: '1', n: 14, lacks: ['߳', '௞'] },
      // known：∈ 和分子里的小号 k 现在是 � 并报警（不再静默出错），还没认出来。
      { s: '1', n: 14, has: ['k\\in Z'], known: true },
    ] },
    { file: 'MAV/2003 MAV Exam 1.pdf', corpus: true, note: 'G024：Symbol 字体（Mac 编码）里的 θ、π、∫ 不能读成 q、p、Ú', checks: [
      { s: 'A', n: 3, has: ['\\int_{0}^{\\frac{\\pi }{3}}(a\\sin (\\theta )+b\\cos (\\theta ))d\\theta'], lacks: ['Ú', 'd\\mathrm{q}'] },
    ] },
    // 指数归属（第 50-B 轮 P1；G016）：选项行上方的指数属于本选项，区域切分不能把它分给上一个选项。
    { file: '2018/NEAP/MAS 2018 NEAP EXAM 2.pdf', corpus: true, note: 'G016：选项 B、C 的 (r1)^{1/n} 的指数印在本行上方，不能落到上一个选项', checks: [
      { s: 'A', n: 6, has: ['(r_{1})^{\\frac{1}{n}}\\operatorname{cis}'], lacks: ['(r_{1})\\operatorname{cis}'] },
    ] },
    { file: 'Elite/2019 Maths Methods 3 _ 4 (version 1)/2019 Methods 3 & 4 v1 Exam 2.pdf', corpus: true, note: 'G043：高括号 (x−75/6) 右上角的平方不能丢', checks: [
      { s: 'B', n: 3, has: ['\\right)^{2}+\\frac{3}{2}'], lacks: ['\\right)+\\frac{3}{2}'] },
    ] },
    // 矩阵拆列（第 49 / 51 轮验收 G005、G088、H079）：右边相邻矩阵的行标签搜索不能把左边矩阵的最后一列拿走；
    // 上一行的正文单词（“defined as” 的 as）不能当列标签。
    { file: 'FHS/2021/2021 Methods Trial Exam 2.pdf', corpus: true, note: 'H079：2×2 矩阵 [[−2,0],[0,3]] 不能拆成一列加一列行标签', checks: [
      { s: 'A', n: 6, has: ['\\begin{bmatrix} -2 & 0 \\\\ 0 & 3 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}'], lacks: ['\\text{as}'] },
    ] },
    { file: 'Heffernan/2021-heffernan-exam-2.pdf', corpus: true, note: 'G088：b 小问的 [[a,0],[0,b]] 不能拆列', checks: [
      { s: 'B', n: 3, has: ['\\begin{bmatrix} a & 0 \\\\ 0 & b \\end{bmatrix}'] },
    ] },
    // ID1：同一份卷里同号的不同题（Further 各模块的 Q1、SACE 的同号题）ID 不能相同。
    // APEX（ATHENA ARCHITECT 学生卷，Typst + Libertinus Serif；合成卷、已参与开发，不是盲测）。
    // 1) 函数名识别跨过了词间空格：remains inside 里的 "s in" 被当成 sin、height and 里的 "t an" 被当成 tan，两个词粘成一个。
    // 2) 分值印在小问第一行右侧时，小问的续行被当成"下一问的共同背景"，挪进了下一问。
    // APEX A2：续页标题 "Question 3 (continued)"、"Question 1 continued" 是页面附属文字，不能混进小问（Kilbaha、MAV、ATHENA）。
    { file: '2005/[Specialist] 2005 Kilbaha Exam 2.pdf', corpus: true, note: 'APEX A2：续页标题不能混进小问', checks: [
      { n: 3, lacks: ['Question3(continued)'] },
    ] },
    { file: '../athena/architect/exam-2.pdf', corpus: true, note: 'APEX A2：ATHENA 续页标题', checks: [
      { s: 'B', n: 1, lacks: ['Question1continued'], partHas: { c: ['The sign remains inside'] } },
      { s: 'B', n: 5, lacks: ['Question5continued'] },
    ] },
    { file: '../athena/architect/exam-1.pdf', corpus: true, note: 'APEX：分值在首行的小问，续行不能挪到下一问', checks: [
      { n: 3, partHas: { a: ['their coordinates'] }, partLacks: { b: ['their coordinates'] } },
      { n: 5, partHas: { b: ['each resulting interval'] }, partLacks: { c: ['each resulting interval'] } },
      { n: 6, partHas: { c: ['Justify your answer'] } },
      { n: 7, has: ['\\begin{cases} kx(2-x) & \\text{if}'] },
    ] },
    { file: '../hyperion/hb1-s1-T-ncm-libertinus.pdf', corpus: true, note: 'HYPERION H1/H2：拼装的三行花括号（几段的标注是字母）；分段各行第二列对齐', checks: [
      { n: 14, has: ['\\begin{cases} 6x & \\text{if}', '3-x & \\text{if}'], lacks: ['\\mathrm{D}_{\\mathrm{B}}'] },
      { n: 9, has: ['3x+2 & \\text{if}'] },
    ] },
    { file: '../hyperion/hb1-s1-T-ncm-libertinus.pdf', corpus: true, note: 'HYPERION H1：Typst 的拉长箭头由几段拼成（标注是 . / 数字），按几何认，放在字母基线上', checks: [
      { n: 10, has: ['\\overrightarrow{AB}=3i-2j', '|\\overrightarrow{AB}|'], lacks: ['\\overrightarrow{.}'] },
    ] },
    { file: '../hyperion-fresh/hb1-s3-T-cambria.pdf', corpus: true, note: 'HYPERION H1：Cambria Math 三行花括号尺寸变体，形状认不出时标注与墨迹一致即可', checks: [
      { n: 14, has: ['\\begin{cases} 7x & \\text{if}', '8-x & \\text{if}'] },
    ] },
    { file: '../hyperion/hb1-s1-T-cambria.pdf', corpus: true, note: 'HYPERION H1：Cambria Math 的尺寸变体括号走另一条识别路线，也要量墨迹', checks: [
      { n: 9, has: ['\\begin{cases} 3x+2 & \\text{if}'] },
      { n: 3, has: ['\\begin{pmatrix} 3 & 8 \\\\ 7 & 3 \\end{pmatrix}'] },
      { n: 11, has: ['\\left( 1+\\frac{1}{n} \\right)^{n}'] },
    ] },
    { file: '../athena/architect/exam-2.pdf', corpus: true, note: 'HYPERION H1：相邻几行各自的高括号不能拼成一个括号（拼装段必须相互重叠）', checks: [
      { s: 'A', n: 1, has: ['C. \\(\\displaystyle [\\frac{3}{2},\\infty )\\)', 'D. \\(\\displaystyle (-\\infty ,\\frac{3}{2})\\)', 'E. \\(\\displaystyle [0,\\frac{3}{2}]\\)'] },
    ] },
    { file: '../athena/architect/exam-2.pdf', corpus: true, note: 'APEX A3：根号里的分数；句号加空格是句子边界', checks: [
      { s: 'A', n: 16, has: ['\\sqrt{\\frac{0.24}{100}}'], lacks: ['{}_{\\sqrt{100}}'] },
      { s: 'B', n: 2, partHas: { e: ['\\(q\\). \\(\\mathrm{B}\\) retains'] }, partLacks: { e: ['q.\\mathrm{B}'] } },
    ] },
    { file: '../athena/architect/exam-2.pdf', corpus: true, note: 'APEX：sin/tan 不能跨词识别；小问续行归属', checks: [
      { s: 'A', n: 20, words: ['has integer'], noWords: ['hasinteger'] },
      { s: 'B', n: 1, words: ['remains inside'], noWords: ['remainsinside'], partHas: { b: ['sign of positive area'] }, partLacks: { c: ['sign of positive area'] } },
      { s: 'B', n: 2, words: ['probabilities in'], noWords: ['probabilitiesin'] },
      { s: 'B', n: 4, words: ['height and', 'seat and'], noWords: ['heightand', 'seatand'] },
      { s: 'B', n: 5, words: ['point and', 'its intersection'], noWords: ['pointand', 'itsintersection'], partHas: { b: ['answer.'] }, partLacks: { c: ['answer.'] } },
    ] },
    { file: '../newcorpus/vcaa/2010furmath2-w.pdf', corpus: true, note: 'ID1：各模块的 Q1 不能共用一个 source_id', checks: [] },
    { file: 'SACE/2010.pdf', corpus: true, note: 'ID1：同号题不能共用一个 source_id（Q16 公式解析失败是已有问题，另有待办）', knownParse: ['16'], checks: [] },
    { file: '../newcorpus/vcaa/2019furmath1-w.pdf', corpus: true, note: 'G005：4×4 系数矩阵的最后一列不能拆出去', checks: [
      { s: 'B', n: 5, has: ['2 & 2 & 0 & -2 \\\\'] },
    ] },
    // 负号的编码错位（第 54 轮验收 K041、K125）：
    // VCAA 2006 的 Times 子集字体把 Windows 编码的 – (0x96) 标成 Mac 编码的 ñ；
    // MAV 2011 的 Symbol 子集字体从 ! 开始重新编号，! " # $ 实际是 − → { ( 等，要按字形认。
    { file: '../newcorpus/vcaa/2006mmcas1-w.pdf', corpus: true, note: 'K041：y = 9 − 3x² 的负号不能读成 ñ', checks: [
      { n: 9, has: ['y=9-3x^{2}'], lacks: ['ñ'] },
      { n: 7, has: ['f:[-5,1]\\to R'], lacks: ['ñ'] },
    ] },
    { file: '../newcorpus/vcaa/2006specmath1-w.pdf', corpus: true, note: 'K041 同类：e^{−x}、2xy − 9y² 的负号', checks: [
      { n: 6, has: ['y=e^{-x}'], lacks: ['ñ'] },
      { n: 1, has: ['2xy-9y^{2}+9=0'], lacks: ['ñ'] },
    ] },
    { file: '2011/MAV/2011 MAV Trial Exam 2.pdf', corpus: true, note: 'K125：Symbol 子集字体重新编号，! 是负号，不能照标注输出', checks: [
      { n: 10, has: ['Ae^{-ax}+Be^{bx}'], lacks: ['!'] },
      { n: 3, page: 3, has: ['4x^{2}+9y^{2}-8x+36y+4=0'], lacks: ['!'] },
      { n: 16, has: ['c=2i-3j-k', 'b=3\\ j-5k'], lacks: ['j!5k', 'i!3j'] },
      // known：MT-Extra 子集字体里的向量波浪线也被编成 !，形状对不上任何参考字形，现在单独成行。
      { n: 16, lacks: ['! !'], known: true },
      // known：g′(a)、g″(a) 的撇号字体不同，仍是 g!(a)、g!!(a)。
      { n: 9, has: ["g'(a)"], known: true },
      { n: 5, page: 3, has: ['g:[-1,1]\\to R'], lacks: ['!'] },
    ] },
    // knownParse：Section 1 的高括号分段（⎛⎜⎝ 等）没有组装成括号，本轮之前就是乱码（另一问题）。
    { file: 'MAV/2014 MAV Exam 2.pdf', corpus: true, knownParse: ['1', '2', '4', '9', '22'], note: 'K125 同类：负号要认出；高括号的分段不能认成 |（会把括号变成绝对值）', checks: [
      { s: '2', n: 2, has: ['g(x)=-10\\sin', 'f(x)=-2'], lacks: ['\\sin |\\frac'] },
      // 第 57 轮：选项 C 是 3/2^{4/3} + 4，分母的底数 2 不能丢（不能拼成 3/(4/3)）。
      { s: '1', n: 13, lacks: ['\\frac{3}{\\frac{4}{3}}'] },
    ] },
    // 波浪线下面的向量下标（第 54 轮验收 K002、K036）：r 下面有 ~，下标 A、B 写在波浪线右下方，
    // 基线比 r 低约 0.7 em。波浪线先并进字母后，下标离本行太远，会单独成行，两条位置向量无法区分。
    { file: '2019/Heffernan/2019-heffernan-exam-2.pdf', corpus: true, note: 'K002：r_A(t)、r_B(t) 的下标不能单独成行', checks: [
      { s: 'A', n: 13, has: ['\\underset{\\sim}{\\mathrm{r}}_{A}(t)=t', '\\underset{\\sim}{\\mathrm{r}}_{B}(t)=(t+2)'], lacks: ['\\(A\\)\\(B\\)'] },
    ] },
    { file: '2003/[Specialist] 2003 Heffernan Exam 2.pdf', corpus: true, note: 'K036：r_A(t)、r_B(t) 的下标不能单独成行', checks: [
      { n: 5, has: ['\\underset{\\sim}{r}_{A}(t)=5\\sin', '\\underset{\\sim}{r}_{B}(t)=2\\cos'], lacks: ['\\)\n\\(A\\)\nand', '\\)\n\\(B\\)\nwhere'] },
    ] },
    // 分母里根号前面的因子（第 54 轮验收 K066）：根号框的顶是它的横线，比同一行字母的顶高很多，
    // 按“最贴近分数线的一行”筛选时，同一基线的 x 被当成下一行扔掉。
    { file: '2003/[Specialist] 2003 MAV Exam 1.pdf', corpus: true, note: 'K066：选项 E 是 7/(x√(x²−49))，分母的 x 不能丢', checks: [
      { s: 'A', n: 17, has: ['E.\\(\\frac{7}{x\\sqrt{x^{2}-49}}\\)'], lacks: ['\\)\n\\(x\\)'] },
    ] },
    // 公式画成填充轮廓（第 58 轮根因普查：MAV 2009/2010 的 \overline{=} 一类）：字母、数字不在文字层，
    // 要按正文字体的形状认；= 的两横同时被读成横线，不能再当上划线；一条拆成几段的路径不能从页面原点画起。
    { file: '2010/MAV/2010 MAV Trial Exam 2.pdf', corpus: true, note: 'TITAN P1：轮廓字形 y=1/f(x)、x=a、x=b', checks: [
      { s: '1', n: 1, has: ['y=f(x)', 'y=\\frac{1}{f(x)}', 'asymptotes at \\(x=a\\) and \\(x=b\\)'], lacks: ['\\overline{=}', 'Ι'] },
      // TITAN P1：括号 (c, 1/d) 由轮廓恢复；轮廓字自己的边不当横线（3π/2 不能排成带上划线的 �，减号两条边不拼成 -/-）。
      { s: '1', n: 1, has: ['\\left( c,\\frac{1}{d} \\right)'] },
      { s: '1', n: 5, has: ['\\le \\frac{3', '-\\sqrt{3}'], lacks: ['\\overline{�}', '\\frac{-}{-}'] },
      { s: '1', n: 16, has: ['=0'], lacks: ['=\\theta'] },
      // TITAN P1：向量箭头画成一块轮廓（细横杆 + 右端箭头），盖在两个字母上方；不能变成只盖一个字母的上划线，也不能丢。
      { s: '1', n: 16, has: ['\\overrightarrow{OA}.\\overrightarrow{OC}=0', '|\\overrightarrow{OA}|=|\\overrightarrow{OC}|', '\\overrightarrow{OC}=\\overrightarrow{AB}'], lacks: ['\\overline{O}', '\\overline{B}', '\\overline{A}', '\\overline{C}'] },
      { s: '1', n: 14, has: ['\\overrightarrow{OX}=m', '\\overrightarrow{OY}=\\underset{\\sim}{i}+2', '\\overrightarrow{OZ}=-\\underset{\\sim}{i}'], lacks: ['\\overline{O}'] },
      // 向量下方的波浪线也画成轮廓：认成 \utilde，不静默丢。
      { s: '1', n: 15, has: ['|\\underset{\\sim}{a}|=5', '|\\underset{\\sim}{a}+\\underset{\\sim}{b}|'] },
      { s: '2', n: 1, has: ['x\\in \\left[ -1,1 \\right]'], lacks: ['\\overline{[}', '-\\overline{'] },
      // 函数名整块画成轮廓：词典只排序候选，每个字母仍要有形状证据（sec、cos⁻¹、sin(y₂)）；和 1 同形的希腊字母 Ι 不能出现。
      { s: '2', n: 1, has: ['g(x)=\\sec (2x)', 'f(x)=\\cos ^{-1}(x)'] },
      { s: '1', n: 10, has: ['=x-\\sin \\left( y \\right)', 'X_{3}-\\sin \\left( y_{2} \\right)'] },
      { s: '1', n: 2, has: ['\\sin ^{-1}\\left( ax+b \\right)'] },
      { s: '1', n: 4, lacks: ['Ι'] },
    ] },
    // 同一系列（TITAN P1 矢量证据恢复）：|z| 的竖线在 z、+、i 都是轮廓时也要配对（H069、K108）；一条细竖条的两条边只算一条竖线；
    // (x-9)^2 的括号组装成盒子后，上标 2 仍是上标，不能自成一行排到括号前面。
    { file: '2009/MAV/2009 MAV Trial Exam 2.pdf', corpus: true, note: 'TITAN P1：轮廓绝对值、高括号后的指数', checks: [
      { s: '1', n: 5, has: ['|z|+|z+i|=2'] },
      { s: '2', n: 2, has: ['|z+1+\\sqrt{3}i|\\le |z|'], lacks: ['||'] },
      { s: '1', n: 9, has: ['\\frac{2x+1}{\\left( x-9 \\right)^{2}}', '\\frac{B}{\\left( x-3 \\right)^{2}}'], lacks: ['2\\ \\left('] },
      { s: '1', n: 8, has: ['\\frac{3'], lacks: ['\\overline{�}'] },
      { s: '1', n: 7, has: ['=\\cot (ax)'] },
      { s: '1', n: 12, has: ['\\sin '], lacks: ['Ι'] },
      // 宽轮廓（一整块画的 arcsin/arccos）：拆开按函数名词典认；y 不能按小字号重认成 f。
      { s: '1', n: 8, has: ['y=\\arcsin \\left( x+2 \\right)', 'y=2\\ \\arccos \\left( -x-1 \\right)'], lacks: ['f=2'] },
      // MathType 公式（12 pt，正文 10.8 pt）：sin( 一块轮廓里带着高括号，剥掉括号再按函数名认（cot、tan 里的 t 不是括号）；
      // 轮廓字画的公式不当成图（整条公式原来被丢掉）；按自身高度推字号认数字，整组基线跟着它们走（小数点不丢）。
      { s: '2', n: 1, has: ['\\sin (\\theta )=\\frac{x}{2}', '0\\le \\theta \\le \\frac{\\pi }{2}', '\\sin (2\\theta )', 'x=2\\ \\sin (\\theta )'] },
      { s: '2', n: 1, has: ['\\sqrt{4-x^{2}}dx=2\\ \\sin ^{-1}\\left( \\frac{x}{2} \\right)'] },
      { s: '1', n: 4, has: ['t\\in \\left( \\frac{\\pi }{3},\\frac{\\pi }{2} \\right)'] },
      { s: '1', n: 10, has: ['f(x)dx+m', 'f(x)dx-b'] },
      { s: '2', n: 2, has: ['z^{6}-64=0'] },
      { s: '2', n: 4, has: ['3\\ \\sin (\\pi t)'] },
      { s: '2', n: 5, has: ['\\sin (\\theta )=0.6'] },
      { s: '1', n: 7, has: ['\\frac{3\\pi }{8}', '\\frac{8\\pi }{3}', '=\\cot (ax)'] },
      // ATLAS II：原页是 4a²/b²。以前的输出丢了平方（只能断言 rac{4a}{b}）；上标认回来、分母按主字号定行后，整式对上原页。
      { s: '1', n: 3, has: ['\\frac{4a^{2}}{b^{2}}', '\\frac{b^{2}}{a^{2}}', '-\\frac{4b^{2}}{a^{2}}'] },
      { s: '1', n: 11, has: ['(x-4\\sqrt{2-x})dx', '(u-4\\sqrt{u})du'] },
      { s: '1', n: 12, has: ['1+0.1\\ \\sin '] },
      { s: '1', n: 16, has: ['-34.75'], lacks: ['\\eta'] },
      { s: '1', n: 17, has: ['\\pi +0.5', '4\\pi +2'] },
      { s: '1', n: 20, has: ['2\\sqrt{4-2t}', '2\\sqrt{2t+4}'] },
    ] },
    // 同一系列（F023）：负号是很薄的填充矩形；0 和 θ 的区别在中间一横，那一横是单独画的细矩形，要归到 θ 这个字形里。
    { file: '2010/MAV/2010 MAV Trial Exam 1.pdf', corpus: true, note: 'TITAN P1：轮廓负号 x³−1、0 和 θ', checks: [
      { n: 5, has: ['y=\\frac{x^{3}-1}{x}'], lacks: ['\\overline{=}'] },
      { n: 4, has: ['(1-\\sqrt{3}i)=0\\}'] },
      { n: 9, has: ['t\\ge 0'] },
      { n: 3, has: ['(\\theta )', '\\operatorname{cis} (\\theta )'] },
      { n: 2, has: ['y=\\arcsin \\left( 2x \\right)'] },
    ] },
    // 同一系列（TITAN P1 全量复核）：轮廓画的 h，竖笔的边和顶上的衬线也被读成斜线 + 横线，不能再拼出一个根号（√√h）。
    { file: '2009/MAV/2009 MAV Trial Exam 1.pdf', corpus: true, note: 'TITAN P1：轮廓字自身的边不拼根号', checks: [
      { n: 10, has: ['8\\sqrt{h}\\text{cm}^{3}'], lacks: ['\\sqrt{\\sqrt'] },
    ] },
    // 同一系列（TITAN 报告第 3.4 节）：= 也画成两条很薄的填充矩形。上面那条正好在数学轴附近，
    // 不能被薄负号规则当成 −（2cos(3x)+1=0 变成 +1-0，意思变了）。
    { file: 'MAV/2009 MAV Exam 1.pdf', corpus: true, note: 'TITAN：轮廓画的 = 不是 −', checks: [
      { n: 2, has: ['(x)=0'], lacks: ['(x)-0'] },
      // 宽轮廓（一串字画成一块）自己的边不当横线、竖线；认不出时不改变同一行其他字。
      { n: 1, has: ['e^{2x}-3'] },
      { n: 6, has: ['y=|f\\left( x \\right)|'] },
      { n: 7, has: ['\\left( p,f\\left( p \\right) \\right)'] },
      { n: 8, has: ['3600\\pi'] },
    ] },
    // knownParse：Q11 的公式乱码在 base65 就已存在（同一字体的函数名、竖线未认出，另一问题）。
    // TITAN P1：MAV 2006 的 Mathematical Pi 字体（MMVariableA/B、MMRelation、MMArrow、MMaGreek）把括号、→、≤、∈、θ 排在 ASCII 码位上，
    // PDF 标注是 ] g ^ h 6 @ " # ! i r。按字形认；斜体 π 认不出时是 �（安全拒识），不能是 r。
    { file: 'QAT/2026-MME-VIC-U34-NA-EX2-QATS.docx', corpus: true, note: 'HYPERION H2（Word 公式）：等式数组每行能分成表达式 + 条件才是分段函数，列边界是作者打的空格或逗号', checks: [
      { s: 'A', n: 16, has: ['\\begin{cases} \\frac{x-1}{15} & 1\\le x<4 \\\\ \\frac{11-x}{35} & 4\\le x\\le 11 \\\\ 0 & \\text{otherwise} \\end{cases}'] },
      { s: 'B', n: 4, has: ['2.4 \\left( \\frac{1+e}{e} \\right){e}^{- \\frac{t-7}{7}} & 7\\le t<14'] },
    ] },
    { file: 'QAT/2025-MME-VIC-U34-NA-EX1-QATS.docx', corpus: true, note: 'HYPERION H2（Word 公式）：逗号分列', checks: [
      { n: 8, has: ['\\begin{cases} ax-b{x}^{3}, & 0\\le x\\le p \\\\ 0, & elsewhere \\end{cases}'] },
    ] },
    { file: '2026/2026 QATS/2026-MSP-VIC-U34-NA-EX2-QATS.docx', corpus: true, note: 'HYPERION H2（Word 公式）：参数方程组没有条件列，不是分段函数', checks: [
      { s: 'A', n: 9, has: ['\\begin{aligned}x={\\cos }^{5} t'], lacks: ['\\begin{cases}'] },
    ] },
    { file: 'QAT/2015 QAT Exam 2.pdf', corpus: true, note: 'HYPERION H1：墨迹拼装的括号按墨迹上下沿定范围，顶行不被切掉', checks: [
      { s: '2', n: 1, has: ['\\begin{bmatrix} 7 \\\\ 6 \\\\ 4 \\\\ \\frac{17}{2} \\end{bmatrix}'] },
    ] },
    { file: 'TSSM/2006-tssm-exam-2.pdf', corpus: true, note: 'HYPERION H2：分段函数的列边界不落在表达式内部（不紧挨运算符）', checks: [
      { s: 'A', n: 7, lacks: ['(x-2)^{2} & +1'] },
    ] },
    { file: 'TSSM/2024-tssm-units-3-4-exam-2.pdf', corpus: true, note: 'HYPERION H1/H2：Word 拼装花括号认成分段函数；列边界不紧挨关系符', checks: [
      { s: '1', n: 17, has: ['\\begin{cases} x^{3}-27,x\\le 2 \\\\ bx^{2}-15x-1, & x>2 \\end{cases}'], lacks: ['x\\le & 2'] },
    ] },
    { file: 'MAV/2006 MAV Exam 2.pdf', corpus: true, note: 'TITAN P1：自定义编码数学字体按字形恢复', checks: [
      { s: '2', n: 2, has: ['f:[-5,5]\\to R', 'g(f(x))', '\\log _{e}(21)', 'r:[0,20]\\to R'], lacks: [']x', 'f]x', '6-5'] },
      { s: '1', n: 16, has: ['x\\in R\\setminus \\{\\frac{1}{2}\\}'], lacks: ['\\subset', 'x!R'] },
      { s: '1', n: 9, has: ['\\tan (2\\theta )'], lacks: ['2i)', '{4r}'] },
      { s: '1', n: 11, has: ["f'"], lacks: ['\\mathrm{l}'] },
      // HYPERION：MathType 重编码字体的标注已被形状推翻，花括号不能按标注 ) 认（原样保留 �）。
      { s: '2', n: 4, lacks: ['f(t)=)'] },
      // TITAN P1（base81 复核）：高括号组装成括号盒子后，(½)^{¼} 的分数指数前面是盒子，也要归到这一行；
      // 指数里的小括号组 e^{-(x²/2)} 按上下标归行，不按高括号的半高。
      { s: '1', n: 17, hasLine: ['D. \\((\\frac{1}{2})^{\\frac{1}{4}}+1+(\\frac{3}{2})^{\\frac{1}{4}}\\)'], lacks: ['\\begin{pmatrix}'] },
      // ATLAS III P8：原页下限是 −∞。旧期望 \int_{\infty}^{\infty} 把丢了负号的输出钉成了“正确”，按原页改正（负下限的负号现在跟着下限）。
      { s: '1', n: 20, hasLine: ['\\int_{-\\infty }^{\\infty }e^{-(x^{2}/2)}dx'], lacks: ['\\int_{\\infty }^{\\infty }'] },
    ] },
    { file: 'MAV/2006 MAV Exam 1.pdf', corpus: true, note: 'TITAN P1：同一套 Pi 字体（另一份卷）', checks: [
      { n: 1, has: ['f:R\\setminus \\{3\\}\\to R'], lacks: ['"R'] },
      { n: 2, has: ['x\\in [-'], lacks: ['[-r,r]'] },
    ] },
    // TITAN P2 ATLAS：图的主体本身就是字形轮廓（点图的点、受力图和坐标图的标注），离坐标轴超过 16。
    // 第一版不让字形轮廓之间接力，图形区被切小，点和标注漏进题干（base88）。
    { file: '../newcorpus/vcaa/2026-NHT-GeneralMaths1.pdf', corpus: true, note: 'ATLAS：点图的点属于图', checks: [
      { n: 2, lacks: ['\\cdot'] },
      { n: 3, lacks: ['\\cdot'] },
    ] },
    { file: '2019/NEAP/2019-neap-exam-2.pdf', corpus: true, note: 'ATLAS：受力图的标注属于图', checks: [
      { s: 'A', n: 16, lacks: ['respectively. \\(4\\ \\mathrm{N}'] },
    ] },
    { file: '2023/MAV/2023-mav-exam-2.pdf', corpus: true, note: 'ATLAS：坐标图的标注属于图', checks: [
      { s: 'A', n: 12, lacks: ['O(0,0'] },
    ] },
    // TITAN P2 ATLAS：放宽阈值的轮廓认字只在符号表里挑“最像的”，去掉 200 块上限后暴露出来：上标 8 认成 ε、∞ 认成 ⎨（拼成大括号）、
    // 上标 1 认成 ]。现在放宽认出的字要在全套参考字形里也排第一，π 那条放宽只接受 π；认不出就弃权（�），不输出形近的别的字。
    // ATLAS II：符号表里没有数字、字母，小号上标的 8、² 和 0 认不出（或被认成 ε、θ）。和全套参考在两个尺度上一致认出才采用，
    // 认出的上标保留原始位置，由版面判断是上标；拆开的连通块也用同一套证据（θ 没有中间一横是 0）。
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：全套参考两尺度认回小号轮廓字', checks: [
      { s: '1', n: 5, has: ['(2x+1)^{8}'] },
    ] },
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：拆开的连通块不把 0 认成 θ', checks: [
      { s: '2', n: 2, has: ['P(0,0)'], lacks: ['\\theta,\\theta'] },
    ] },
    { file: 'MAV/2010 MAV Exam 1.pdf', corpus: true, note: 'ATLAS II：认回上标 ²', checks: [
      { n: 7, has: ['T:R^{2}\\to R^{2}'] },
    ] },
    // ATLAS II：一条路径里画了 −∞ 两个字。整块认不出时不能整块当一个 �：认得出的负号要留下，认不出的 ∞ 单独保留。
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：轮廓按连通块保留不确定性（−∞ 的负号）', checks: [
      { s: '1', n: 6, lacks: ['E. \\((�,1]'] },
    ] },
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：轮廓按连通块保留不确定性（−∞ 的负号）', checks: [
      { s: '1', n: 6, lacks: ['E. \\((�,1]'] },
    ] },
    // ATLAS II base97/98 全量核页发现：
    // (1) 分数按主字号定行时，上标只能是字母数字、宿主只能是字母数字或右括号：由横线得来的减号字号偏小，曾被当成 1 的上标排出分母（−1−i√3 → −1 i√3）。
    { file: '../nested/2008__MAV__2008 MAV Trial Exams/2008 MAV Trial Exam 1.pdf', corpus: true, note: 'ATLAS II：分母里的减号不是上标', checks: [
      { s: '2', n: 2, hasLine: ['\\frac{1+i}{-1-i\\sqrt{3}}'] },
    ] },
    // (2) 认回的 ∞ 这类符号放回本行基线，不是上标（Times 的 ∞ 比参考高 0.13 字号）。
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：认回的 ∞ 在本行基线上', checks: [
      { s: '1', n: 6, has: ['C. \\((0,\\infty )\\)', 'D. \\((1,\\infty )\\)'], lacks: ['^{\\infty'] },
    ] },
    // (3) 大型运算符不会是正文高度的小轮廓（tan 的 n 认成 ∏）。
    { file: 'MAV/2010 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II：tan 里的 n 不是 ∏', checks: [
      { s: '1', n: 6, lacks: ['\\prod'] },
    ] },
    // (4) 行内小分数（π/4、1/2）的分子分母不能因“比组里最大的字小”被当成上标排除（base97：\frac{\pi}{4} 成 -^{\pi}）。
    { file: 'TSSM/2019-tssm-exam-2.pdf', corpus: true, note: 'ATLAS II：行内小分数按关系认上标', checks: [
      { s: 'A', n: 1, has: ['B. \\(\\displaystyle \\frac{\\pi }{2}\\) and'] }, { s: 'B', n: 4, has: ['\\frac{1}{8}'] },
    ] },
    // (5) 插图碎片压在别的轮廓上、离字又远，不做全参考恢复（base98 把 Tip 灯泡的螺纹认成 +）。
    { file: '2024/2024 Insight/2024 TE_Specialist Maths 1_Solns.pdf', corpus: true, knownParse: ['1', '3', '4', '5', '10'], note: 'ATLAS II：灯泡图标碎片不恢复成 +', checks: [
      { n: 1, lacks: ['+++'] }, { n: 5, lacks: ['+++'] },
    ] },
    // ATLAS II L1：画成轮廓的高积分号（全套参考第一名 ∫、领先明显）恢复成竖直叠放的大运算符；旧规则在一侧找不到上下限时，
    // 按上下限的顶边 / 底边贴着积分号补找。上下限 1 和 I、l 分不开，保留 �，不按数学上合理补成 1。
    { file: '2009/MAV/2009 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS II L1：轮廓积分号和上下限', checks: [
      { s: '1', n: 10, has: ['\\int_{a}^{b}f(x)dx', '\\int_{a}^{b}f(x)dx+m', '\\int_{a}^{m}f(x)dx-b'] },
      // ATLAS III P4：原页 C、D 的下限是 1。旧断言记的是当时保留的 �；紧贴积分号的上下限按自身位置在三种取样下比位图，
      // 都只认出 1（位图差 0.007，第二名 ι 0.18），改成原页内容。
      { s: '1', n: 14, has: ['\\pi \\int_{0}^{', '\\int_{1}^{2}4'], lacks: ['\\int_{�}'] },
    ] },
    // ATLAS II L1：指数开头的负号画成一条短横线，抬在 e 的右上方、紧挨着小分数 x/2：按“宿主右上方、上标左边”的关系认成负号，
    // 并进分数盒子；以前横线没人用，负号丢，x/2 隔着一个负号宽挂不上 e，成了单独一行。
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS II L1：指数里的负号', checks: [
      { s: '2', n: 2, has: ['2xe^{-\\frac{x}{2}}'] },
    ] },
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II L1：指数里的负号', checks: [
      { s: '2', n: 2, has: ['2xe^{-\\frac{x}{2}}'] },
    ] },
    // ATLAS II L2：高括号起头的一行把同基线的 −3e 当成自己的小字，和 Find 拆成两行；指数 x²+1 在另一行找不到宿主，
    // d/dx(−3e) 被挤到 b 小问。按两行正常字号文字的基线合并。
    { file: 'FHS/2022/2022 MM Units 3&4 Exam 1 (MAV).pdf', corpus: true, note: 'ATLAS II L2：同基线的两行合并，指数找回宿主', checks: [
      { n: 1, has: ['Find \\(\\displaystyle \\frac{d}{dx}(-3e^{x^{2}+1})'], lacks: ['{}^{x^{2}+1}'] },
    ] },
    // ATLAS II L2 跨行孤行接管：只有小字的一行抬在下一行一个字形右上方的空白里，是那个字形的指数，并回去。
    // 大字号括号（不是拼装括号）后的 ⁿ，和抬得比上标归行范围还高的斜分数指数（分子、分母各成一行）。
    // 保护（ATLAS III P2 分层抽样发现）：分子最贴近分数线的是下标 f₁′ 的 1，这一行仍是大字的行，′ 不能丢。
    { file: '2024/2024 QATS/16. QATS Exam 1 - 2024.pdf', corpus: true, note: '保护：下标不决定分子行的范围', checks: [
      { n: 8, lacks: ['\\frac{f_{1}(x)}{f_{1}(x)}', '\\frac{f_{n}(x)}{f_{n}(x)}'] } ] },
    { file: 'MAV/2008 MAV Exam 1.pdf', corpus: true, note: 'ATLAS III P2：指数是画线小分数 −t/10，上一行的大字不能算分子', checks: [
      { n: 2, has: ['\\(\\displaystyle A(t)=8e^{-\\frac{t}{10}},t\\ge 0\\)'], lacks: ['e^{t\\ -\\ 10}'] } ] },
    { file: 'NEAP/2010 NEAP Exam 2.pdf', corpus: true, note: 'ATLAS III P2：外层和指数的分数线都是破折号串（指数 3/2）', checks: [
      { s: 'Section 1', n: 15, has: ["C. \\(\\displaystyle -\\frac{f'(x)}{2(f(x))^{\\frac{3}{2}}}\\)"], lacks: ['^{--', "{f'(x)}{3}", "{f'(x)}{\\frac{3}{2}}"] } ] },
    { file: 'Kilbaha/2017 Kilhaba Exam 2.pdf', corpus: true, note: 'ATLAS II L2：大字号括号后的指数单独成行', checks: [
      { s: 'B', n: 4, has: ['\\((a^{m}+b^{m})^{n}\\), find the values of'], lacks: ['\\(n\\)\n\\((a^{m}+b^{m})\\)'] },
    ] },
    { file: 'TSFX/2005-tsfx-exam-1.pdf', corpus: true, note: 'ATLAS II L2：斜分数指数单独成行', checks: [
      { n: 10, has: ['A \\(f(x)=-e^{(3x)}\\)\nB \\(f(x)=e^{(-3x)}\\)', 'C \\(f(x)=-e^{(x'], lacks: ['\\((-3x)\\)\nB'] },
    ] },
    // ATLAS II L1（frozen 全量 base101 复核发现）：积分号上限是小分数 π/2 时，积分号不算分母候选，分数照常组装，整体挂成上限；
    // 下限 −2 的负号（横线画的，字号抄自旁边的 2）跟着 2 一起算小字，不能和 then 一起被拼成矩阵；
    // 上下限没拼完整的（π/3 的 π、3π 的 3）不挂，不拿碎片当上下限。
    { file: '2010/MAV/2010 MAV Trial Exam 1.pdf', corpus: true, note: 'ATLAS II L1：小分数上限', checks: [
      { n: 6, has: ['\\int_{m}^{\\frac{\\pi }{2}}\\sec '] },
    ] },
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II L1：下限负号、正文不进矩阵', checks: [
      { s: '1', n: 15, has: ['then \\(\\displaystyle \\int_{-2}^{1}'], lacks: ['\\text{hen}'] },
    ] },
    { file: 'MAV/2010 MAV Exam 2.pdf', corpus: true, note: 'ATLAS II L1：碎片不当上下限', checks: [
      { s: '1', n: 22, lacks: ['\\int_{\\pi }', '\\int^{3}'] },
    ] },
    // ATLAS II：题干 “The transformation T:R²→R² with rule” 下面紧挨着矩阵。T:R 和左边正文以正常字距相连，是正文，不是矩阵列标签。
    { file: 'MAV/2010 MAV Exam 1.pdf', corpus: true, note: 'ATLAS II：正文行不当矩阵列标签', checks: [
      { n: 7, lacks: ['The transformation \\(\\to R', 'overset{T:R}'] },
    ] },
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS：认不准的轮廓弃权（8 不是 ε）', checks: [
      { s: '1', n: 5, lacks: ['\\varepsilon'] },
      // 填充画的 < 不是 ]：方括号开口一侧的点只在上下两端，< 的尖在中间。
      { s: '1', n: 5, hasLine: ['B. \\(m<0\\)', 'E. \\(m<1\\)'] },
    ] },
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS：认不准的轮廓弃权（∞ 不是大括号）', checks: [
      { s: '1', n: 6, lacks: ['(\\left\\{ ,1]'] },
    ] },
    // 弃权不等于丢：r 下面的向量波浪线放宽认成 ∼ 被全套参考否决后，保留成 �，不能变成没有标记的 r(t)。
    { file: '2008/MAV/2008 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS：弃权的轮廓保留成 �', checks: [
      { s: '2', n: 1, lacks: ['velocity, \\(r(t)'] },
    ] },
    { file: 'MAV/2010 MAV Exam 2.pdf', corpus: true, note: 'ATLAS：认不准的轮廓弃权（1 不是 ]）', checks: [
      { s: '1', n: 17, lacks: ['\\frac{]}{3}'] },
      // θ 不被否决，交给中间一横的证据改成 0：S₀ 的下标 0 不能变成 �。
      { s: '1', n: 16, lacks: ['S�=['] },
      { s: '1', n: 17, has: ['f(0)<0'] },
    ] },
    // TITAN P2 ATLAS：MathType 的高方括号画成同一列上下相接的三段轮廓（⎡、细竖条、⎣），以前按 unknown-shape 丢掉，
    // 边被读成竖线和上划线，矩阵成了 \overline{||}。
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS：分段画的高方括号', checks: [
      { s: '1', n: 3, hasLine: ['B. \\(T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=\\begin{bmatrix} 0.5 & 0 \\\\ 0 & -1 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}+\\begin{bmatrix} 0 \\\\ 3 \\end{bmatrix}',
        'C. \\(T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=\\begin{bmatrix} 2 & 0 \\\\ 0 & -1 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}+\\begin{bmatrix} 0 \\\\ -3 \\end{bmatrix}'], lacks: ['\\overline{||}0.5'] },
      // 200 块轮廓上限：E 在这一页第 200 块之后（整页 399 块），以前一块都没看。
      { s: '1', n: 3, hasLine: ['E. \\(T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=\\begin{bmatrix} 0.5 & 0 \\\\ 0 & -1 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}+\\begin{bmatrix} 3 \\\\ 0 \\end{bmatrix}'] },
      { s: '1', n: 19, hasLine: ['A. \\(\\begin{bmatrix} 1 & 1 \\\\ 2 & 4 \\end{bmatrix}\\begin{bmatrix} a \\\\ b \\end{bmatrix}=\\begin{bmatrix} 0.5 \\\\ 1.0 \\end{bmatrix}', 'E. \\(\\begin{bmatrix} 1 & 2 \\\\ 1 & 4 \\end{bmatrix}\\begin{bmatrix} a \\\\ b \\end{bmatrix}=\\begin{bmatrix} 1.0 \\\\ 0.25 \\end{bmatrix}'] },
    ] },
    // TITAN P2 ATLAS：过山车图下面一行的轮廓方程被字形轮廓接力连进图形区，按“图里的字”丢掉，输出成 “by the equation , where”。
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS：图下面的轮廓方程不属于图', checks: [
      { s: '2', n: 1, hasLine: ['equation\\(d=A\\sin(nx)+B\\),where'] },
    ] },
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, knownParse: ['11'], note: 'TITAN：轮廓画的 = 不是 −', checks: [
      { s: '1', n: 7, has: ['+1=0'], lacks: ['+1-0'] },
      { s: '1', n: 10, has: ["g'\\left( x \\right)"] },
      { s: '1', n: 12, has: ['x\\in R'] },
      { s: '2', n: 2, has: ['Q\\left( a,f\\left( a \\right) \\right)'] },
      // TITAN P1：MathType 把一条公式里同一字体的字（f、x、g…）画成一条路径，中间夹着另外画的括号，总宽超过 60 被整条丢掉。
      // 拆成一个个字大小的连通块再认（scatterOutline）。
      { s: '1', n: 1, has: ['f:[-4,2)\\to R'] },
      // TITAN P2 ATLAS：四次函数图下面五个选项全是轮廓，字形轮廓一行接一行连进图形区，整段按“图里的字”被静默丢掉（base85 五个选项为空）。
      { s: '1', n: 4, hasLine: ['A. \\(f(x)=(x-a)(x-c)(x-b)^{2}', 'B. \\(f(x)=-(x-a)(x-c)(x-b)^{2}', 'C. \\(f(x)=(x+a)(x-c)(x+b)^{2}',
        'D. \\(f(x)=-(x+a)(x-a)(x+b)^{2}', 'E. \\(f(x)=-(x-a)(x-b)(x-c)^{2}'] },
      // ATLAS III P3：原页 A 是 g(x)=|2−x|−3。旧断言记的是当时缺 = 的输出（\quad），宽轮廓按词读回 = 之后改成原页内容。
      { s: '1', n: 2, has: ['g\\left( x \\right)=|2-x|-3'], lacks: ['g\\left( x \\right)\\quad |2-x|'] },
      { s: '1', n: 3, has: ['g\\left( x \\right)=\\frac{2x-1}{x+3}', 'g\\left( x \\right)=2f\\left( x+3 \\right)-1', 'g\\left( x \\right)=f\\left( 2x+3 \\right)-1'] },
      // Q4 的选项紧挨着上面的图，字形轮廓把它们和图连成一片，仍按图里的字丢掉（和 base74 一样，未修好）。
      { s: '1', n: 9, has: ['\\frac{1}{x}-\\frac{3}{2\\sqrt{x}}', '\\frac{2}{x}-\\frac{3\\sqrt{x}}{2}'] },
      // ATLAS III P4：原页 A 是 f′(x)sin(f(x))。旧断言记的是当时丢了外层大括号的输出（\sin \ f(x)），成对高括号恢复后改成原页内容。
      { s: '1', n: 10, has: ["f'\\left( x \\right)\\sin \\left( f\\left( x \\right) \\right)", "-f'\\left( x \\right)\\cos \\left( f\\left( x \\right) \\right)"], lacks: ["\\sin \\ f\\left( x"] },
      // 保护（复核 base76）：积分下限画在加粗题号 “Question 15” 下方，不能借题号的基线，否则题号被打断、Q15 并进 Q14。
      { s: '1', n: 14, lacks: ['estion'] },
      { s: '1', n: 15, has: ['u\\left( x \\right)dx=8'] },
    ] },
    // 保护（复核 base76）：按自己的大小重认的轮廓要认得很像（≤0.20），图里的轮廓不能硬认成 C。
    { file: '../newcorpus/vcaa/2020furmath2-w.pdf', corpus: true, note: 'TITAN：图里的轮廓不能认成 CC', checks: [
      // C 区两个模块各有一道 C1，两道都查。
      { s: 'C', n: 1, occ: 1, lacks: ['�CC'] },
      { s: 'C', n: 1, occ: 2, lacks: ['�CC'] },
    ] },
    // TITAN P1（H030）：Word 的单字形高括号（Cambria Math）标注是 . 0 1 /，比一行还高的字形不信这种标注，按形状认成括号，
    // 并按墨迹高度当高括号，矩阵元素才能归进括号。
    { file: 'TSSM/2019-tssm-exam-2.pdf', corpus: true, note: 'TITAN：单字形高括号 ( [ ] ) 不是 . 0 1 /', checks: [
      { s: 'A', n: 13, has: ['T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=\\begin{bmatrix} -2 & 0 \\\\ 0 & 1 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}+\\begin{bmatrix} 3 \\\\ 4 \\end{bmatrix}',
        '\\begin{bmatrix} -1 & 0 \\\\ 0 & 2 \\end{bmatrix}'], lacks: ['T.0y1/'] },
      { s: 'A', n: 1, has: ['-2\\cos \\left( \\frac{x-\\pi }{4} \\right)-1'] },
    ] },
    // 保护（复核 base78）：只否决会被采用的可信标注。标注本来就不可信（埃塞俄比亚文、空白）的字体按形状认得好好的，
    // 不能因为同一行有高括号就把 f(x)、T(t) 的普通括号拉到另一行。
    { file: 'Engage/2012 Engage Exam 1.pdf', corpus: true, note: 'TITAN：普通括号不能被拉出 f(x)', checks: [
      { n: 1, has: ['f(x)=\\sin (2x)e^{3x}', "f^{'}\\left( \\frac{\\pi }{2} \\right)"] },
      { n: 4, has: ['T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=A\\begin{bmatrix} x \\\\ y \\end{bmatrix}+b'] },
    ] },
    { file: 'QAT/2016-qats-exam-2.pdf', corpus: true, note: 'TITAN：普通括号不能被拉出 T(t)', checks: [
      { s: 'B', n: 1, has: ['T(t)=20-4\\cos '] },
      // TITAN P1（lineMerge）：标注不可信的单字形高括号也按高括号排版，同基线的两行合并，矩阵和 f(x) 都对。
      { s: 'A', n: 10, has: ['T\\left( \\begin{bmatrix} x \\\\ y \\end{bmatrix} \\right)=\\begin{bmatrix} 2 & 0 \\\\ 0 & -1 \\end{bmatrix}\\begin{bmatrix} x \\\\ y \\end{bmatrix}+\\begin{bmatrix} -1 \\\\ 2 \\end{bmatrix}'] },
      // TITAN P1（base81 复核）：同基线的几个高盒子先归能归进已有行的，E. 和后面的公式在同一行。
      { s: 'A', n: 9, hasLine: ['E. \\(\\frac{2!}{1!1!}'] },
    ] },
    // 保护（TITAN base82 复核）：同基线高盒子不能固定从左往右归行——公式在句首时最左边的盒子离正文最远，会自成一行排到句子后面。
    { file: '2010/MAV/2010 MAV Trial Exam 2.pdf', corpus: true, note: 'TITAN：句首的高括号公式和 simplifies to 同一行', checks: [
      { s: '1', n: 8, hasLine: ['(a\\operatorname{cis} (\\frac{\\pi }{3}))^{3}(b\\operatorname{cis} (\\frac{\\pi }{6}))^{2}\\) simplifies to'] },
    ] },
    // knownParse：Q16 的 ° 公式解析失败在本轮之前就有（另一问题）。
    { file: 'SACE/2016.pdf', corpus: true, note: 'TITAN：置信区间两个根号在同一行', knownParse: ['16'], checks: [
      { n: 16, hasLine: ['p\\quad 1.96\\sqrt{\\frac{p(1-p)}{n}'] },
    ] },
    // 保护（TITAN 全量复核 base75，5fb98db 的副作用）：字形轮廓不当图的曲线以后，散点图的点、网络图的节点、坐标轴的箭头
    // 也是填充轮廓，图没认出来，坐标刻度、节点的点漏进题干。字形轮廓连成的一片还要有坐标轴、连线或很多段线才是图。
    { file: '../newcorpus/vcaa/2023genmath1-w.pdf', corpus: true, note: 'TITAN：点图的刻度不进题干', checks: [
      { n: 1, lacks: ['134 135 136'] },
    ] },
    { file: '../newcorpus/vcaa/2026-NHT-GeneralMaths1.pdf', corpus: true, note: 'TITAN：点图的点和刻度不进题干', checks: [
      { n: 2, lacks: ['5 6 7 8 9 10'] },
    ] },
    { file: '../newcorpus/vcaa/2025-GeneralMaths1_0.pdf', corpus: true, note: 'TITAN：网络图的节点不进题干', checks: [
      { n: 36, lacks: ['\\cdot'] },
    ] },
    { file: '2021/NEAP/2021-neap-exam-1.pdf', corpus: true, note: 'TITAN：复平面的刻度不进题干', checks: [
      { n: 10, lacks: ['–1.5 –1.0'] },
    ] },
    { file: '2019/NEAP/2019-neap-exam-2.pdf', corpus: true, note: 'TITAN：受力图的阴影线不进题干', checks: [
      { s: 'A', n: 16, lacks: ['//60'] },
    ] },
    // 保护（TITAN 全量复核，cd8f73e 的副作用）：分母里补回同一行的字母时，夹在中间的 − 和括号也要一起补，
    // 否则 π/2 − arccos(2 − x) 的 − 和括号被留在分数外面，quotient rule 的 − 掉到下一行。
    { file: '2018/2018 Specialist Mathematics NHT Exam 2.pdf', corpus: true, note: 'TITAN：分母 π/2 − arccos(2 − x) 完整', checks: [
      { n: 3, page: 3, has: ['\\frac{3x}{\\frac{\\pi }{2}-\\arccos (2-x)}'] },
    ] },
    { file: '2004/[Specialist] 2004 Heffernan Exam 2.pdf', corpus: true, note: 'TITAN：quotient rule 分子里的 − 不能掉出分数', checks: [
      { n: 5, has: ['\\frac{v\\frac{du}{dx}-u\\frac{dv}{dx}}{v^{2}}'] },
    ] },
    // 保护（TITAN P1 全量复核）：路径起点修好后，第 8 页的图形区不再盖住整个下半页；选项里斜线拼成的根号，
    // 左下的小钩是单独的填充轮廓，属于根号，不能变成 √ 前的 �。
    { file: '2006/NEAP/2006 NEAP Trial Exam 2.pdf', corpus: true, note: 'TITAN P1：根号小钩不是未知符号', checks: [
      { s: '1', n: 16, has: ['20\\sqrt{2}g', '10\\sqrt{2}g'], lacks: ['�'] },
    ] },
    // 保护（TITAN P1 全量复核）：解答里 “Tip” 旁边的手绘小图标由几十块互相叠着的笔触画成，不能认成 ∴、×。
    // knownParse：这几题的其他公式在 P1 之前就解析失败（另一问题）。
    { file: '2024/2024 Insight/2024 TE_Specialist Maths 1_Solns.pdf', corpus: true, knownParse: ['1', '3', '4', '5', '10'], note: 'TITAN P1：Tip 图标的笔触不是字形', checks: [
      { n: 1, lacks: ['{}^{\\therefore }'] }, { n: 3, lacks: ['{}^{\\therefore }'] },
    ] },
    // 小字号的行内分数（第 54 轮验收 K012）：Word 把行内分数的分子分母排成小字号（7.8 / 11），
    // 分数线在数学轴上，分母低于基线。不能因为字号小就当成上下标（f(x)=^{…}、x=_{b}^{a}）。
    { file: 'QAT/2024-qats-units-3-4-exam-1.pdf', corpus: true, note: 'K012：f(x) = (ax − bx²)/√x、x = a/b 是行内分数，不是上下标', checks: [
      { n: 4, has: ['f(x)=\\frac{ax-bx^{2}}{\\sqrt{x}}', 'x=\\frac{a}{b}'], lacks: ['=^{\\frac', 'x=_{b}^{a}'] },
    ] },
    // 上面两条字号规则只用于文字层：扫描页的字号是按墨迹估的。第一次全量比较时，这两条规则让扫描页的公式还原路线
    // 读到的选项行变多，整页从普通文字行换成了公式还原，Q19 原本可读的选项全变成乱码。
    { file: 'FHS/2021/2021 Unit 3 Methods Exam 2.pdf', corpus: true, note: '扫描页：行内分数的字号规则不能改变整页的还原路线', checks: [
      { s: 'A', n: 19, has: ['A.x=-3,y=2', 'C.x=3,y=2'] },
      // 第 58 轮：同一基线补字只补字母、数字，句点不能补进分母。
      { s: 'A', n: 8, lacks: ['\\frac{X}{.3}'] },
    ] },
    { file: 'NEAP/2008 NEAP Exam 2.pdf', corpus: true, scan: true, note: '第 58 轮全量：选项 B 是 8/3，句点不能补进分母', checks: [
      { s: '1', n: 17, has: ['\\frac{8}{3}'], lacks: ['\\frac{8}{.3}'] },
    ] },
    // 放宽的宽度规则只用于单个字母的分子分母：3/2^{4/3}、1/2^{1/5} 的分母底数 2 没收进来时，不能拼成 3/(4/3)、1/(1/5)。
    { file: 'MAV/2021-mav-exam-1.pdf', corpus: true, note: '1/2^{1/5} 的底数 2 不能丢', checks: [
      { n: 4, lacks: ['\\frac{1}{\\frac{1}{5}}'] },
    ] },
    // 指数里的小分数紧跟在抬高的负号后面（e^{-x/10}），属于指数，不能按行内分数拉到基线上。
    { file: 'Insight/2021-insight-exam-2.pdf', corpus: true, note: 'e^{−x/10} 的指数分数不能拉出指数', checks: [
      { s: 'A', n: 10, lacks: ['^{-}\\frac{x}{10}'] },
      // 保护（复核 base76）：图里的轮廓不能按自己的大小硬认成 i、1。
      { s: 'B', n: 1, lacks: ['i1\\)'] },
    ] },
    // 分数前的负号（第 51 轮验收 H018、H072）：负号是单独的 “–”，后面的分数线是一串 “-”，负号不能被并进分数线。
    { file: 'NEAP/2007 NEAP Exam 2.pdf', corpus: true, note: 'H018：选项 D 是 −769/4，负号不能丢（否则 D、E 相同）', checks: [
      { s: '1', n: 9, has: ['-\\frac{769}{4}'] },
    ] },
    { file: '2007/NEAP/2007 NEAP Trial Exam 2.pdf', corpus: true, note: 'H072：−3π/4 ≤ Arg(z) 的负号不能丢', checks: [
      { s: '1', n: 5, has: ['-\\frac{3\\pi }{4}\\le'] },
    ] },
    // 积分上下限归属（第 51 轮验收 H056、H051）：同一行两个积分号时，右边那个积分的上下限不能被左边的积分“认领”后丢掉。
    { file: '2017/NEAP/Specialist Maths NEAP Exam 1 Questions Booklet 2017.pdf', corpus: true, note: 'H056：右边积分的上下限 1/p 到 1', checks: [
      { n: 6, has: ['\\int_{\\frac{1}{p}}^{1}\\frac{1}{1+u^{2}}du'] },
    ] },
    // 字形恢复（第 50-B 轮，机制级）：编码证据优先，形状只在同一字体家族里比，认不出的保持拒识。
    { file: 'girton/2016-girton-exam-2.pdf', corpus: true, note: 'Symbol 字体私有区 U+F0xx 按 Symbol 编码解码（U+F020 是空格），不能变成 �', checks: [
      { s: 'B', n: 2, lacks: ['�'] },
    ] },
    { file: 'Heffernan/2023-heffernan-units-3-4-exam-2.pdf', corpus: true, note: '同上：选项字母两边的 Symbol 空格不能变成 �', checks: [
      { s: 'A', n: 1, lacks: ['�'] },
    ] },
    { file: 'QAT/2015 QAT Exam 2.pdf', corpus: true, note: '一个字形画完的高方括号（尺寸变体）和 × 要认出来：同一个字在两张参考表里各有一份时不算歧义', checks: [
      { s: '1', n: 1, lacks: ['([(y)�)'] },
    ] },
    // 保护：前几轮修好的导数撇号、版权页脚、组合修饰符不能被字形恢复破坏（第 49 轮中间版本出过这些问题）。
    // knownParse：Q15 的公式乱码在 b96304e 就已存在（另一问题）。
    { file: 'SACE/2015.pdf', corpus: true, knownParse: ['15'], note: '保护：Symbol 字体的撇号 ′ 是导数，不能变成向量箭头', checks: [
      { n: 12, has: ["f'(x)"], lacks: ['f⃗'] },
      // TITAN P1 全量复核（base70）：矩阵外的高括号不能当成这一行的主字号，否则正常字全成了上下标、小问 a 的标题丢了。
      { n: 14, has: ["f'(x)=A\\begin{bmatrix}", 'V_{\\mathrm{T}}(t)=A\\begin{bmatrix}'], lacks: ['{}_{\\mathrm{T}}^{V}', '(^{x})'] },
    ] },
    // TITAN P1 全量复核（base70）：图里标注 y = x² 的 = 画成两条细直条的一块轮廓，按形状就是 =；认不出的 ² 留成 �，不能连 = 一起丢。
    // 保护（TITAN P1 全量复核 base71）：画成一条细轮廓的分数线不能按形状认成 −（那样分数全散了）。只有两三条叠着的细直条才按形状认成 = / ≡。
    { file: 'Legac/2020 MM 3&4 Exam2 paper New.pdf', corpus: true, note: '保护：轮廓分数线不是负号', checks: [
      { s: 'A', n: 6, has: ['\\frac{45}{8}'] },
      { s: 'A', n: 2, has: ['\\left( \\frac{1}{5},2 \\right]'] },
    ] },
    { file: '2016/MAV/2016 MAS MAV Trial Exam 2.pdf', corpus: true, note: '保护：轮廓分数线不是负号', checks: [
      { s: 'A', n: 4, has: ['y=-\\frac{11}{3}'], lacks: ['\\surd'] },
    ] },
    // knownParse：Q6 的积分上下限乱码在 base65 就已存在（另一问题）。
    { file: '2023/Insight/2023-insight-exam-2.pdf', corpus: true, knownParse: ['6'], note: 'TITAN P1：两条细直条的轮廓就是 =', checks: [
      { s: 'A', n: 1, has: ['y=x'], lacks: ['y�x'] },
    ] },
    { file: 'Kilbaha/2010 Kilbaha Exam 1.pdf', corpus: true, note: '保护：页脚的 © 要认出来，页脚不能混进题干', checks: [
      { n: 1, lacks: ['KILBAHA PTY'] }, { n: 5, lacks: ['KILBAHA PTY'] },
    ] },
    { file: 'Engage/2016-engage-a-exam-1.pdf', corpus: true, note: '保护：组合附加符号 ^ 是 \\hat，不能变成向量箭头', checks: [
      { n: 9, has: ['\\hat{p}'], lacks: ['p⃗'] },
    ] },
    { file: 'NEAP/2018 NEAP Exam 1.pdf', corpus: true, note: '扫描件文字层题号前有杂点：“. Question 4 (4 marks)”', scan: true, total: [7, 40], checks: [] },
    { file: 'Engage/2006-engage-a-exam-1.pdf', corpus: true, note: '只有公式是文字、正文和题号是画出来的轮廓：要整页 OCR', scan: true, total: [10, 40], checks: [] },
    { file: 'Engage/2017-engage-exam-1.pdf', corpus: true, note: '同上，较新的版式', scan: true, total: [11, 40], checks: [] },
    // after：先在同一页面里跑另一份卷子，结果必须和单独跑一样（确定性矩阵 d736f6d 发现：一纸两页的切分判断
    // 用了上一份卷子的 OCR worker，单独跑 4 题 60 分，排在 IARTV 1994 后面只剩 1 题 11 分）。
    // ATLAS III P2：Word 卷不建 ATLAS 证据图；排在 PDF 后面跑时，不能留着那份 PDF 的 ATLAS 页面。
    { file: 'Legac/2017-legac-exam-1.docx', corpus: true, after: 'Legac/2017-legac-exam-1.pdf', atlasIsolated: true, note: 'ATLAS 证据图按文件隔离', checks: [] },
    { file: 'Legac/2017-legac-exam-1.pdf', corpus: true, after: 'MAV/2008 MAV Exam 1.pdf', atlasIsolated: true, note: 'ATLAS 证据图按文件隔离（PDF 接 PDF）', checks: [] },
    // ATLAS III P5：L3 影子结构树。原页核对：p16 y²/3（旧引擎排成 2 f）、p6 (y−3)²/6（旧引擎把 y 当下标、括号断开）——L3 结构对；
    // 字形 y 读成 f 是 L0 的字体编码问题，两套引擎一样，这里只锁结构。
    { file: '2010/MAV/2010 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS III P5：L3 影子互斥与已核结构样本', l3: { units: 200, agree: { frac: 70 }, has: ['\\frac{f^{2}}{3}', '\\frac{( f - 3 )^{2}}{6}'] }, checks: [] },
    // ATLAS III P3：宽轮廓里的函数名。sec( 宽 18.4 也剥括号；一条轮廓里画了几个词（sin…cos、= 和 +）按词读；
    // 函数名在词首、词尾（8log）其余逐块严格认；log 的 e 下标照旧。
    { file: 'MAV/2009 (CAS) MAV Exam 2.pdf', corpus: true, note: 'ATLAS III P3：宽轮廓按词读（log 选项）', checks: [
      { s: '1', n: 16, has: ['A.\\(8\\ \\log_{e}(2)-3\\)', 'B.\\(\\log_{e}(24)\\)', 'C.\\(\\log_{e}(6)\\)', 'E.\\(\\log_{e}(16)-3\\)'], lacks: ['()'] },
      { s: '2', n: 2, has: ['a=2\\ \\log_{e}(2)+1', 'f:R\\toR,f(x)=2xe^{-\\frac{x}{2}}', '2xy\\timesf(x+y)=(x+y)f(x)f(y)\\)for'] },
    ] },
    { file: 'MAV/2009 MAV Exam 2.pdf', corpus: true, note: 'ATLAS III P3：一条轮廓里的 sin…cos 和 = +', checks: [
      { s: '1', n: 17, has: ['h(x)=\\sin(x)+\\cos(x)', 'A.\\(-\\frac{4}{\\pi}\\)'], lacks: ['A\\(.'] },
    ] },
    { file: '2009/MAV/2009 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS III P3：tan(、sec( 宽轮廓；分数分子按自己的基线认；选项标号句点', checks: [
      { s: '1', n: 4, has: ['x=\\tan(2t),y=\\sec(2t)'] },
      { s: '1', n: 14, has: ['y=2\\ \\cos(2x)'] },
      { s: '1', n: 20, has: ['\\frac{dv}{dt}=-\\frac{4}{v}', 'A.\\(-2\\sqrt{4-2t}\\)', 'C.\\(4-2\\sqrt{2t}\\)'], lacks: ['A\\(.', 'C\\(.'] },
    ] },
    { file: '2010/MAV/2010 MAV Trial Exam 1.pdf', corpus: true, note: 'ATLAS III P3：sec( 宽轮廓', checks: [
      { n: 10, has: ['N=mg\\ \\sec(\\theta)'] },
    ] },
    { file: '2010/MAV/2010 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS III P3：分子 dy、选项 D. −z 的句点', checks: [
      { s: '1', n: 6, has: ['D.\\(-z\\)'], lacks: ['D\\(.'] },
      { s: '1', n: 10, has: ['\\frac{dy}{dx}=x-\\sin(y)'] },
      // 上标里的 kx 按自己的基线和上标字号认；斜体 kx、ky 的块稍有交叠也按块拆开认。
      { s: '1', n: 12, has: ['y=e^{kx^{2}}', '-2kx\\frac{dy}{dx}+2ky=0', '-2kx\\frac{dy}{dx}-y=0'], lacks: ['�'] },
      { s: '1', n: 4, has: ['B.\\(-1\\lex\\le1\\)'], lacks: ['B\\(.'] },
    ] },
    // 保护（ATLAS III P3 开发中出现过）：只有单个字母紧跟括号才算函数作用；point(s)、Var( 这类多字母词照旧是正文。
    { file: 'TSSM/2013 TSSM Exam 2.pdf', corpus: true, note: '保护：point(s) 不是函数作用', checks: [
      { s: '2', n: 1, lacks: ['\\(p0int(s)\\)'] },
    ] },
    { file: 'Engage/2012 Engage Exam 1.pdf', corpus: true, note: '保护：Var(2X) 不是函数作用', checks: [
      { n: 8, lacks: ['\\textit{Var}'] },
    ] },
    { file: '2009/MAV/2009 MAV Trial Exam 1.pdf', corpus: true, note: 'ATLAS III P3：分子 dy 按自己的基线认', checks: [
      { n: 7, has: ['\\frac{dy}{dx}'] },
    ] },
    // ATLAS III P4：统一局部数学关系（ScriptScope / FractionTopology / OperatorLimit / DelimiterScope）。
    { file: 'TSFX/2020-tsfx-exam-2.pdf', corpus: true, note: 'ATLAS III P4：同一行两个括号指数 3/2 分簇并回宿主行', checks: [
      { s: 'A', n: 12, has: ['y=(4x^{2}-2)^{3/2}', 'y=(x^{2}-2)^{3/2}'], lacks: ['3/2 3/2'] },
    ] },
    { file: 'MAV/2024-mav-units-3-4-exam-2.pdf', corpus: true, note: 'ATLAS III P4：上标字号的括号组是指数的一部分', checks: [
      { s: 'A', n: 19, has: ['e^{-\\frac{1}{2}(\\frac{2x-3}{6})^{2}}'] },
    ] },
    { file: 'TSFX/2005-tsfx-exam-1.pdf', corpus: true, note: 'ATLAS III P4：画出来的斜线恢复斜分数指数', checks: [
      { s: 'A', n: 13, has: ['\\frac{2a^{3/2}}{3}'], lacks: ['a^{3\\ 2}'] },
    ] },
    { file: '2009/MAV/2009 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS III P4：积分上限的小分数、成对高括号、根号里的上标', checks: [
      { s: '1', n: 14, has: ['\\int_{0}^{\\frac{\\pi}{6}}(2\\ \\cos(2x)-1)dx', '\\int_{1}^{2}(4\\ \\cos^{2}(2x)-1)dx', '\\int_{0}^{\\frac{\\pi}{3}}(4\\cos^{2}(2x)-1)dx'], lacks: ['\\overline{6}', '\\overline{3}'] },
      { s: '2', n: 1, has: ['curve\\(y=\\sqrt{4-x^{2}}\\)and', 'when\\(y=\\sqrt{4-x^{2}}\\)is'], lacks: ['\\sqrt{2\\ 4-x}'] },
    ] },
    { file: '2004/[Specialist] 2004 MAV Exam 1.pdf', corpus: true, note: 'ATLAS III P4：同字号的二级上标 e^{−x²}', checks: [
      { s: 'A', n: 14, has: ['(e^{x^{2}}+e^{-x^{2}})dx'], lacks: ['e^{2\\ -x}'] },
    ] },
    { file: '2010/MAV/2010 MAV Trial Exam 1.pdf', corpus: true, note: 'ATLAS III P4：和左括号叠印的 3 归括号内', checks: [
      { s: '', n: 6, has: ['=\\frac{2}{3}\\left(3-\\sqrt{3}\\right)'], lacks: ['\\left(-\\sqrt{3}\\right)3'] },
    ] },
    { file: 'TSFX/2005-tsfx-exam-1.pdf', corpus: true, note: 'ATLAS III P4：上标里画出来的斜分数 e^{(x/3)} 并回宿主', checks: [
      { s: 'A', n: 10, has: ['f(x)=-e^{(x/3)}'], lacks: ['(x\\ 3)'] },
    ] },
    { file: '2013/MAV/SM-Trial-Exam-2.pdf', corpus: true, note: 'ATLAS III P4：图框余量里、紧接正文的一行归正文', checks: [
      { s: '2', n: 3, has: ['\\overrightarrow{OP}=p\\)and\\(\\overrightarrow{OQ}=q'] },
    ] },
    { file: '2009/MAV/2009 MAV Trial Exam 2.pdf', corpus: true, note: 'ATLAS III P4：上标宿主要和这块在竖直方向上挨着（下一行的字、左括号不算）', checks: [
      { s: '1', n: 12, lacks: ['{}^{0}.1'] },
    ] },
    { file: '2024/2024 QATS/16. QATS Exam 2 - 2024.pdf', corpus: true, note: 'ATLAS III P4：坐标轴标签 Im(z) 不按文字流并进正文', checks: [
      { s: 'B', n: 2, lacks: ['\\(\\}\\)\\(\\operatorname{Im}(z)\\)'] },
    ] },
    { file: 'Kilbaha/2007 Kilbaha Exam 2.pdf', corpus: true, note: 'ATLAS III P4：图框余量里、紧接正文的一行归正文', checks: [
      { s: '1', n: 13, has: ['\\(x=a,x=b,x=c,x=d\\)and\\(x=e\\).'] },
    ] },
    { file: 'Heffernan/2013 Heffernan Exam 2.pdf', corpus: true, scan: true, note: 'ATLAS III P4 保护：二级上标并回只认紧挨在左边的宿主，扫描卷的 OCR 字不参与', checks: [
      { s: '1', n: 1, lacks: ['\\pi_{2}'] },
    ] },
    { file: 'Heffernan/1998-heffernan-exam-2.PDF', corpus: true, scan: true, note: 'ATLAS III P4 保护：OCR 读出的纵轴标签不按文字流并进正文', checks: [
      { n: 1, lacks: ['shownbelow.(metres)'] },
    ] },
    { file: 'Heffernan/1998-heffernan-exam-2.PDF', corpus: true, after: 'iartv/1994-iartv-exam-1.PDF', note: '一纸两页的扫描件：切分结果不能取决于前一份卷子', scan: true, total: [4, 60], checks: [] },
    // ATLAS III P8 第三级全量（base105）发现的回退：负的积分下限，负号在积分号左下方，不能留下单独成行。
    { file: '2005/[Specialist] 2005 Kilbaha Exam 1.pdf', corpus: true, note: 'P8：下限 −3π/8 的负号跟着下限', checks: [
      { s: 'Section A', n: 18, has: ['4\\int_{-\\frac{3\\pi }{8}}^{\\frac{3\\pi }{8}}\\cos (4x)dx', '3\\int_{\\frac{\\pi }{8}}^{\\frac{3\\pi }{8}}\\cos (4x)dx'],
        lacks: ['\\int_{\\frac{3\\pi }{8}}^{\\frac{3\\pi }{8}}', '\\(-\\)\nB.'] } ] },
    { file: 'MAV/2022-mav-exam-2.pdf', corpus: true, note: 'P8：下限 / 上限 −3π/4 的负号', checks: [
      { s: 'Section A', n: 16, has: ['2\\int_{-\\frac{3\\pi }{4}}^{\\frac{\\pi }{4}}(g(x)-f(x))dx', '\\int_{-\\frac{3\\pi }{4}}^{\\frac{5\\pi }{4}}(g(x)-f(x))dx',
        '\\int_{\\frac{\\pi }{4}}^{-\\frac{3\\pi }{4}}(g(x)-f(x))dx'], lacks: ['\\int_{\\frac{3\\pi }{4}}'] } ] },
    { file: 'FHS/2022/2022 MM Units 3&4 Exam 2 (MAV).pdf', corpus: true, note: 'P8：同上（同一套题的另一份文件）', checks: [
      { s: 'Section A', n: 16, has: ['2\\int_{-\\frac{3\\pi }{4}}^{\\frac{\\pi }{4}}(g(x)-f(x))dx'], lacks: ['\\int_{\\frac{3\\pi }{4}}'] } ] },
    // 分母是带上标的 e^{1.96} / 5^{1−2m}：整串上标都不算分母主行，宿主 e / 5 不能被挤出分母。
    { file: 'NEAP/2015 NEAP Exam 2.pdf', corpus: true, note: 'P8：分母 e^{1.96} 的 e', checks: [
      { s: 'Section 1', n: 9, has: ['\\frac{1}{e^{1.96}}'], lacks: ['\\frac{1}{1.96}'] } ] },
    { file: 'NEAP/2020-neap-exam-1.pdf', corpus: true, note: 'P8：分母 5^{1−2m} 的 5 不能丢（这题仍未修好，只保护不再丢底数）', checks: [
      { n: 4, lacks: ['\\frac{1}{1-2m}'] } ] },
  ];

  async function runFile(path, corpus) {
    const url = corpus ? `/tmp-fixtures/corpus/${path.split('/').map(encodeURIComponent).join('/')}` : `/tmp-fixtures/vcaa/${path}`;
    const name = path.split('/').pop();
    const response = await fetch(url);
    // 本机没有这份卷子：记为缺失（MISSING），既不算通过，也不算普通失败。
    if (!response.ok) throw Object.assign(new Error(`本机没有测试卷 ${path}`), { missing: true });
    const blob = await response.blob();
    const type = name.endsWith('.pdf') ? 'application/pdf' : 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    const transfer = new DataTransfer();
    transfer.items.add(new File([blob], name, { type }));
    $('provider').value = 'rules';
    $('provider').dispatchEvent(new Event('change'));
    $('file').files = transfer.files;
    $('file').dispatchEvent(new Event('change', { bubbles: true }));
    await new Promise((resolve) => setTimeout(resolve, 300));
    $('analyze').click();
    await new Promise((resolve) => setTimeout(resolve, 500));
    for (let i = 0; i < 1500 && state.abort; i++) await new Promise((resolve) => setTimeout(resolve, 200));
    return state.questions;
  }

  async function runCase(item) {
    const failures = [];
    if (item.after) await runFile(item.after, item.corpus);
    const list = await runFile(item.file, item.corpus);
    // TITAN 身份（ID1）：source_id 是题库主键，同一份卷里重复会互相覆盖；record_id 与 tools/corpus/export_contract.py 同一规则。
    const rows = exportRows(false);
    const ids = rows.map((row) => row.source_id);
    if (new Set(ids).size !== ids.length) failures.push(`source_id 重复 ${ids.length - new Set(ids).size} 个`);
    const records = rows.map((row) => row.record_id);
    if (records.some((id) => !/^[0-9a-f]{12}:/.test(id || '')) || new Set(records).size !== records.length) failures.push('record_id 缺失、格式不对或重复');
    // 证据状态（APEX，titan-evidence/v1）：每题都有；文字层有 U+FFFD 的题不能报成 not_verified；引擎永远不报 confirmed。
    rows.forEach((row) => {
      const e = row.evidence || {};
      const text = [row.text || '', ...(row.sub_parts || []).map((p) => p.text || '')].join(' ');
      if (e.schema !== 'titan-evidence/v1' || !['known_defect', 'insufficient_evidence', 'not_verified'].includes(e.question)) failures.push(`Q${row.question_number} 证据状态缺失或取值不对`);
      else if (text.includes('\ufffd') && e.question !== 'known_defect') failures.push(`Q${row.question_number} 有 U+FFFD 却没标 known_defect`);
    });
    const marks = list.reduce((sum, q) => sum + (q.marks || 0), 0);
    if (item.total && (list.length !== item.total[0] || marks !== item.total[1])) failures.push(`总数：${list.length} 题 ${marks} 分，应为 ${item.total.join(' 题 ')} 分`);
    // 切题截图：PDF 的每道题都要有。Word 没有页面，继续用文字。
    if (item.file.endsWith('.pdf') && list.some((q) => !q.snapshot)) failures.push('有题没有切题截图');
    // 切题对账：没有漏掉的内容、没有两题重叠、去侧边竖条没有涂掉内容。
    // 训练语料的版式五花八门（说明页、答题纸），裁图对账只对 VCAA 和自备卷做严格要求。
    if (item.file.endsWith('.pdf') && !item.corpus) {
      const flags = (state.meta.crop_audit || []).filter((entry) => entry.type !== 'note');
      if (flags.length) failures.push(`裁图对账有 ${flags.length} 处可疑：${flags.map((f) => `${f.type}@p${f.page}`).join('、')}`);
    }
    // VCAA 试卷的题号行都要记下位置，组卷时才能换成新题号。校内卷的 “Part A | 标题” 不换。
    if (/^20\d\d/.test(item.file) && !item.corpus) {
      const missing = list.filter((q) => !q.heading_box).map((q) => `${(q.section || '').slice(-1)}${q.question_number}`);
      if (missing.length) failures.push(`没有记下题号位置：${missing.join('、')}`);
    }
    // glyphAlternatives：形状相同、编码不可靠的字形（o / omicron）要在字形证据里留下候选，而不是悄悄定成一个。
    if (item.glyphAlternatives && !((state.meta.glyph_evidence || {}).entries || []).some((e) => (e.alternatives || []).length)) failures.push('字形证据里没有记下候选');
    if (item.flagged !== undefined && list.filter((q) => q.math_problems.length).length !== item.flagged) failures.push('待核对题数变了');
    if (item.scoredB !== undefined) {
      const count = list.filter((q) => (q.section || '').endsWith('B')).flatMap((q) => q.sub_parts.filter((p) => p.marks)).length;
      if (count !== item.scoredB) failures.push(`B 区计分小问 ${count}，应为 ${item.scoredB}`);
    }
    // l3：ATLAS III P5 的 L3 影子结构树（不改输出）。互斥（同一叶子不进两个结构、同一处墨迹不用两次）、
    // 结构单元数量下限、某类结构和旧引擎一致的下限、某些 L3 写法要出现在差异记录里（旧引擎拆开或排错、L3 结构对的已核原页样本）。
    if (item.l3) {
      const l3 = ((state.meta || {}).atlas_l0 || {}).l3;
      if (!l3) failures.push('没有 L3 影子记录');
      else {
        if (l3.tree_dup) failures.push(`L3 树里有 ${l3.tree_dup} 个节点被两个结构共用`);
        if (l3.dup_ids > l3.old_dup_ids) failures.push(`L3 同一墨迹用了两次：${l3.dup_ids}（旧引擎 ${l3.old_dup_ids}）`);
        if (item.l3.units && l3.units < item.l3.units) failures.push(`L3 结构单元 ${l3.units} 少于 ${item.l3.units}`);
        Object.entries(item.l3.agree || {}).forEach(([type, min]) => {
          const got = ((l3.by_type || {})[type] || {}).agree || 0;
          if (got < min) failures.push(`L3 ${type} 和旧引擎一致 ${got} 少于 ${min}`);
        });
        (item.l3.has || []).forEach((tex) => { if (!(l3.diffs || []).some((d) => d.l3 === tex)) failures.push(`L3 差异记录里没有 ${tex}`); });
      }
    }
    // atlasIsolated：ATLAS 证据图只能是这一份卷的（前一份卷的页面不能留下）。全局页面数必须等于这份卷记下的页数，没有记就是 0。
    if (item.atlasIsolated && ATLAS.pages.size !== (((state.meta || {}).atlas_l0 || {}).pages || 0)) failures.push(`ATLAS 留着别的卷的 ${ATLAS.pages.size} 页`);
    if (item.figures !== undefined && list.reduce((sum, q) => sum + (q.figures || []).length, 0) !== item.figures) failures.push('配图数量变了');
    // 扫描件的题目看裁图，OCR 还原的公式不显示，不要求能渲染。
    // knownParse：已知解析失败、另有待办的题号（记入 known，不算本用例失败）。
    const known = [];
    if (!item.scan) list.forEach((q) => [q.text, ...q.sub_parts.map((p) => p.text)].forEach((text) => (text.match(/\\\[.*?\\\]|\\\(.*?\\\)/gs) || []).forEach((piece) => {
      const sink = (item.knownParse || []).includes(String(q.question_number)) ? known : failures;
      try { window.katex.renderToString(piece.slice(2, -2), { throwOnError: true }); } catch (e) { sink.push(`Q${q.question_number} 公式解析失败：${piece.slice(0, 50)}`); }
    })));
    item.checks.forEach((check) => {
      const sink = check.known ? known : failures;
      const { q, count } = locate(list, check);
      const label = `${check.s || ''}${check.n}${check.page !== undefined ? `@p${check.page}` : ''}${check.occ ? `#${check.occ}` : ''}`;
      if (!q) { sink.push(count > 1 ? `${label} 有 ${count} 道同号题，需要 page/occ/at 定位` : `${label} 没找到`); return; }
      const text = allText(q);
      (check.has || []).forEach((piece) => { if (!text.includes(norm(piece))) sink.push(`${label} 缺少 ${piece}`); });
      (check.lacks || []).forEach((piece) => { if (text.includes(norm(piece))) sink.push(`${label} 不该有 ${piece}`); });
      // words / noWords：保留词间空格比较（norm 会去掉空白，看不出两个词粘在一起）。partHas / partLacks：按小问编号检查文字归属。
      const spaced = [q.text || '', ...q.sub_parts.map((p) => p.text || '')].join(' ').replace(/\s+/g, ' ');
      (check.words || []).forEach((piece) => { if (!spaced.includes(piece)) sink.push(`${label} 缺少词组 ${piece}`); });
      (check.noWords || []).forEach((piece) => { if (spaced.includes(piece)) sink.push(`${label} 不该有粘连词 ${piece}`); });
      const partText = (l) => { const p = q.sub_parts.find((x) => x.label === l); return p ? norm(p.text || '') : null; };
      Object.entries(check.partHas || {}).forEach(([l, pieces]) => pieces.forEach((piece) => { const t = partText(l); if (t === null || !t.includes(norm(piece))) sink.push(`${label}${l} 缺少 ${piece}`); }));
      Object.entries(check.partLacks || {}).forEach(([l, pieces]) => pieces.forEach((piece) => { const t = partText(l); if (t !== null && t.includes(norm(piece))) sink.push(`${label}${l} 不该有 ${piece}`); }));
      // hasLine：必须在同一行里出现（allText 把各行用空格连起来，看不出断行）。
      const rawLines = [q.text || '', ...q.sub_parts.map((p) => p.text || '')].join('\n').split('\n').map((line) => norm(line));
      (check.hasLine || []).forEach((piece) => { if (!rawLines.some((line) => line.includes(norm(piece)))) sink.push(`${label} 同一行里缺少 ${piece}`); });
      // labels 小问编号（按顺序），marks 对应的小问分值（null 表示原卷没有单独给分）。
      if (check.labels && q.sub_parts.map((p) => p.label).join(',') !== check.labels.join(',')) sink.push(`${label} 小问是 ${q.sub_parts.map((p) => p.label).join(',')}`);
      if (check.marks && JSON.stringify(q.sub_parts.map((p) => p.marks)) !== JSON.stringify(check.marks)) sink.push(`${label} 小问分值是 ${JSON.stringify(q.sub_parts.map((p) => p.marks))}`);
      if (check.topic && q.topic !== check.topic) sink.push(`${label} 知识点是 ${q.topic}`);
      Object.entries(check.parts || {}).forEach(([topic, want]) => {
        const got = q.sub_parts.filter((p) => p.topic === topic).reduce((sum, p) => sum + (p.marks || 0), 0);
        if (got !== want) sink.push(`${label} ${topic} ${got} 分，应为 ${want}`);
      });
    });
    failures.known = known;
    return failures;
  }

  (async () => {
    const report = [];
    // 测试期间换成内存题库：测试卷不进真实题库，老师在真实题库里的修改也不会影响测试结果。
    const realDriver = bank.driver;
    bank.use(memoryDriver());
    try {
      // window.regressionOnly = ['QAT/'] 只跑文件名包含这些片段的用例（调试单个问题时用）。
      const only = window.regressionOnly;
      for (const item of CASES.filter((c) => !only || only.some((piece) => c.file.includes(piece)))) {
        let failures;
        let missing = false;
        try { failures = await runCase(item); } catch (e) { missing = Boolean(e.missing); failures = [missing ? e.message : `运行失败：${e.message || e}`]; }
        report.push({ file: item.file, note: item.note, ok: !failures.length, missing, failures, known: failures.known || [] });
        console.log(`${failures.length ? '✗' : '✓'} ${item.file}`, failures);
      }
    } finally {
      clearTimeout(bankTimer);
      bank.use(realDriver);
    }
    window.regressionReport = report;
    console.log(`通过 ${report.filter((r) => r.ok).length} / ${report.length}`);
  })();
})();
