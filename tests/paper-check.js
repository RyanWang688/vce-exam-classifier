/*
 * 组卷检查：用假数据检查抽题规则，不需要试卷文件。
 * 用法：打开页面后在控制台运行
 *   const s = document.createElement('script'); s.src = '/tests/paper-check.js'; document.head.append(s);
 * 结果打印在控制台，也保存在 window.paperCheckReport。
 */
(() => {
  const topics = ['T1', 'T2', 'T3'];
  const levels = ['easy', 'medium', 'hard', ''];
  const types = ['multiple choice', 'extended response'];
  const rows = [];
  for (let i = 0; i < 120; i++) {
    const type = types[i % 5 === 0 ? 1 : 0];
    rows.push({
      source_id: `q${i}`, subject: i % 7 === 0 ? 'General Mathematics' : 'Mathematical Methods', topic: topics[i % 3],
      question_type: type, marks: type === 'multiple choice' ? 1 : 3 + (i % 9), difficulty: levels[i % 4], snapshot: 'x',
    });
  }
  const base = { subject: 'Mathematical Methods', minutes: 60, topics, types, ratio: { easy: 3, medium: 5, hard: 2 }, includeUnlabelled: true };
  const failures = [];
  const minutes = (list) => list.reduce((sum, row) => sum + questionMinutes(row), 0);
  const check = (name, ok) => { if (!ok) failures.push(name); };

  [30, 60, 80, 120].forEach((total) => {
    const { picked } = assemblePaper(rows, { ...base, minutes: total }, seededRandom(7));
    check(`${total} 分钟不超时`, minutes(picked) <= total * PAPER_OVERRUN);
    check(`${total} 分钟凑够九成`, minutes(picked) >= total * 0.9);
    check(`${total} 分钟没有重复`, new Set(picked).size === picked.length);
    check(`${total} 分钟只出本科目`, picked.every((row) => row.subject === base.subject));
  });
  const one = assemblePaper(rows, { ...base, topics: ['T2'], types: ['multiple choice'] }, seededRandom(1)).picked;
  check('只选一个知识点', one.length > 0 && one.every((row) => row.topic === 'T2'));
  check('只选选择题', one.every((row) => row.question_type === 'multiple choice'));
  const hard = assemblePaper(rows, { ...base, ratio: { easy: 0, medium: 0, hard: 1 } }, seededRandom(1)).picked;
  check('只要难题', hard.length > 0 && hard.every((row) => row.difficulty === 'hard'));
  const labelled = assemblePaper(rows, { ...base, includeUnlabelled: false }, seededRandom(1)).picked;
  check('不要未标难度的题', labelled.every((row) => row.difficulty));
  const a = assemblePaper(rows, base, seededRandom(3)).picked.map((row) => row.source_id).join();
  const b = assemblePaper(rows, base, seededRandom(3)).picked.map((row) => row.source_id).join();
  check('同一个种子结果相同', a === b);
  const empty = assemblePaper(rows, { ...base, topics: ['不存在'] }, seededRandom(1));
  check('没有题时给出提示', empty.picked.length === 0 && empty.warnings.length > 0);
  const general = { ...rows.find((row) => row.subject === 'General Mathematics'), question_type: 'multiple choice' };
  check('General 选择题按 2.25 分钟', questionMinutes(general) === GENERAL_CHOICE_MINUTES);
  check('难度换算', difficultyFromFacility(0.7) === 'easy' && difficultyFromFacility(0.5) === 'medium' && difficultyFromFacility(0.3) === 'hard');
  check('NHT 卷不用考试报告', reportDifficulty({ subject: 'Mathematical Methods', paper_type: 'VCAA Exam 2 (NHT)', sitting: 'NHT', year: 2024 }, []) === null);

  // AI 补题的安排和本地检查（不调用 AI）。
  const options = { ...base, minutes: 60, topics: ['T1'], types: ['multiple choice', 'extended response'] };
  const requests = gapRequests(options, [], rows);
  const planned = requests.reduce((sum, request) => sum + questionMinutes(request), 0);
  check('补题凑够时长且不超时', planned <= 60 && planned >= 60 - MINUTES_PER_MARK * 2);
  check('补题只出所选知识点和题型', requests.every((request) => request.topic === 'T1' && options.types.includes(request.question_type)));
  const request = { subject: 'Mathematical Methods', topic: 'T1', question_type: 'extended response', marks: 4 };
  const good = { stem: 'Let \\(f(x)=x^2\\).', options: [], gen_parts: [{ label: 'a', text: 'Find \\(f\'(1)\\).', marks: 2 }, { label: 'b', text: 'Find \\(f\'(2)\\).', marks: 2 }], answers: [], solution: 'x' };
  check('分值合计正确时通过', localChecks(good, request, []).fatal.length === 0);
  const wrongMarks = { ...good, gen_parts: [{ label: 'a', text: 'Find it.', marks: 3 }] };
  check('分值合计不对时拒绝', localChecks(wrongMarks, request, []).fatal.length > 0);
  const copyText = 'Consider the function f defined for all real numbers x by the rule given below and find the derivative at the point';
  const copied = { ...good, stem: copyText };
  check('照抄范例时拒绝', localChecks(copied, request, [{ text: copyText }]).fatal.length > 0);
  const stock = 'The graph of y = f(x) is transformed by a dilation by a factor of 3 from the y-axis followed by a translation of 2 units in the positive direction of the x-axis';
  const reworded = { ...good, stem: stock.replace('factor of 3', 'factor of 5').replace('2 units', '4 units') };
  check('措辞固定但数字换了不算照抄', localChecks(reworded, request, [{ text: stock }]).fatal.length === 0);
  const choice = { stem: 'Q', options: ['1', '2', '3', '4'], gen_parts: [], answers: [{ label: 'MC', value: 'E' }], solution: '' };
  check('选择题答案不在选项里时拒绝', localChecks(choice, { ...request, question_type: 'multiple choice', marks: 1 }, []).fatal.length > 0);
  // 只换字母和数字、题干和小问与样板一一对应的题（真实出题时遇到过）。文字是自编的，不是真题。
  const template = {
    text: 'Consider the functions \\(p:\\mathbb{R}\\to\\mathbb{R}, p(x)=(x-a)^{2}\\) and \\(q:R\\setminus\\{3\\}\\to R, q(x)=\\frac{a}{x-3}\\), where \\(a\\in R\\).',
    sub_parts: [
      { label: 'a', text: 'If \\(a=2\\), find all values of \\(x\\) for which the two graphs meet.' },
      { label: 'b', text: 'Find, in terms of \\(a\\), the coordinates of the turning point of the graph of \\(y=p(x)\\).' },
      { label: 'c', text: 'Hence find the values of \\(a\\) for which the equation \\(p(x)=q(x)\\) has exactly two solutions.' },
    ],
  };
  const isomorph = {
    ...good,
    stem: 'Consider the functions \\(p:R\\to R, p(x)=(x-b)^{2}\\) and \\(q:\\mathbb{R}\\setminus\\{5\\}\\to\\mathbb{R}, q(x)=\\frac{b}{x-5}\\), where \\(b\\in\\mathbb{R}\\).',
    gen_parts: [
      { label: 'a', text: 'If \\(b=4\\), find all values of \\(x\\) for which the two graphs meet.', marks: 1 },
      { label: 'b', text: 'Find, in terms of \\(b\\), the coordinates of the turning point of the graph of \\(y=p(x)\\).', marks: 1 },
      { label: 'c', text: 'Hence find the values of \\(b\\) for which the equation \\(p(x)=q(x)\\) has exactly two solutions.', marks: 2 },
    ],
  };
  const harderRequest = { ...request, template, variations: [VARIATIONS.harder[1]] };
  check('只换字母数字、要求加难时拒绝', localChecks(isomorph, harderRequest, [template]).fatal.some((f) => f.includes('结构')));
  check('只换字母数字、普通仿题时提醒', localChecks(isomorph, { ...request, template, variations: [] }, [template]).notes.some((n) => n.includes('结构')));
  check('结构不同的题不误报', !localChecks(good, harderRequest, [template]).fatal.some((f) => f.includes('结构')));
  check('重出时告诉模型上次的原因', generationPrompt('spec', { ...harderRequest, retry: { reasons: ['原因甲'], stem: '上次的题干' } }).includes('原因甲') &&
    !generationPrompt('spec', harderRequest).includes('previous attempt'));
  check('答案写法不同也算相同', sameAnswer('\\left( 2 \\right)', '(2)'));
  check('不同的答案不算相同', !sameAnswer('2', '3'));

  // 带图的题：图形数据检查和本地画图。
  if (window.math) {
    const graph = { x_min: -3, x_max: 3, y_min: -5, y_max: 5, functions: [{ expr: 'x^3 - 3*x' }, { expr: '1/(x-1)', dashed: true }], points: [{ x: 1, y: -2 }], vertical: [1] };
    check('正常的图通过检查', checkFigure(graph).length === 0);
    check('算不出的函数被拦下', checkFigure({ ...graph, functions: [{ expr: 'x^^2' }] }).length > 0);
    check('看不到的曲线被拦下', checkFigure({ ...graph, functions: [{ expr: 'x + 100' }] }).length > 0);
    check('坐标范围不对被拦下', checkFigure({ ...graph, x_max: -4 }).length > 0);
    const svg = figureSvg(graph);
    check('画出两条曲线和一个点', svg.querySelectorAll('path').length === 2 && svg.querySelectorAll('circle').length === 1);
    check('题目文字里带上图形数据', figureText(graph).includes('y = x^3 - 3*x'));
    // 真实出题时遇到的：端点是无穷大、多画了和坐标轴重合的线、图上标出了答案。
    check('端点是无穷大也能检查', checkFigure({ ...graph, functions: [{ expr: '4 - 0.25*x^2', from: 0, to: Infinity }] }).length === 0);
    const tidied = tidyFigure({ ...graph, functions: [...graph.functions, { expr: '0', dashed: true }], vertical: [0, 1], horizontal: [0] });
    check('去掉和坐标轴重合的线', tidied.functions.length === 2 && tidied.vertical.length === 1 && !tidied.horizontal.length);
    check('发现图上标出了答案', figureLeaks({ figure: { points: [{ x: 3, y: 0 }] }, answers: [{ label: 'c', value: '(-2, 0), (3, 0)' }] }).length === 1);
    const needFigure = localChecks({ ...good, figure: null }, { ...request, wantFigure: true }, []);
    check('要求带图却没给图时拒绝', needFigure.fatal.length > 0);
  } else {
    failures.push('math.js 没有加载，跳过画图检查');
  }

  // 导出 Word：常见公式都能转成 Word 公式，生成的 XML 合法。
  if (window.katex && window.katex.__parse) {
    const formulas = [
      '\\frac{dy}{dx} = 3x^2', '\\int_0^{\\frac{\\pi}{4}} (g(x) - f(x)) \\, dx', '\\sum_{k=1}^{n} k', '\\lim_{x \\to \\infty} e^{-x}',
      '\\sqrt{3}', '\\sqrt[3]{x}', '\\binom{5}{2}', '\\left( x - \\frac{\\pi}{4} \\right)^2', '\\begin{bmatrix} 1 & 2 \\\\ 3 & 4 \\end{bmatrix}',
      'f(x) = \\begin{cases} x & x \\ge 0 \\\\ 0 & \\text{otherwise} \\end{cases}', '\\overrightarrow{AB}', '\\underset{\\sim}{\\mathrm{i}}',
      'x \\in \\mathbb{R} \\setminus \\{0\\}', '\\Pr(X > 1) \\ne \\hat{p}', '\\mathbf{r}(t) = 250(1 - e^{-0.2 t})\\mathbf{i}', '\\theta \\le \\frac{\\pi}{2}',
    ];
    const failed = formulas.filter((tex) => !latexToOmml(tex));
    check(`公式都能转成 Word 公式（没转成的：${failed.join('，')}）`, failed.length === 0);
    const xml = `<r xmlns:m="m" xmlns:w="w">${formulas.map(latexToOmml).join('')}${textParagraphs('Let \\(f(x)=x^2\\) & <a>.\n\\[ \\int_0^1 f(x)\\,dx \\]')}</r>`;
    check('Word 公式和段落是合法的 XML', !new DOMParser().parseFromString(xml, 'application/xml').querySelector('parsererror'));
    const integral = latexToOmml('\\int_0^1 x \\, dx = \\frac{1}{2}');
    const runText = (xmlText) => [...xmlText.matchAll(/<m:t[^>]*>([^<]*)<\/m:t>/g)].map((m) => m[1]).join('');
    const end = integral.indexOf('</m:nary>');
    check('积分号后面的式子放进积分里，等号留在外面', runText(integral.slice(integral.lastIndexOf('<m:e>', end), end)) === 'x dx' && runText(integral.slice(end)).startsWith('='));
    check('ℝ 用空心字母', latexToOmml('\\mathbb{R}').includes('ℝ'));
  } else {
    failures.push('KaTeX 没有加载，跳过 Word 公式检查');
  }

  // 题库搜索：词尾变化、近义词、整句、来源和知识点都能搜到，按匹配程度排序，全不中时退到部分匹配。
  {
    const make = (id, text, topic, extra = {}) => ({ source_id: id, subject: 'Mathematical Methods', topic, text, sub_parts: [], snapshot: 'x', source: { year: 2019, publisher: 'NEAP', label: 'NEAP 2019' }, ...extra });
    const saved = paperState.rows;
    paperState.rows = [
      make('s1', 'Find the derivative of f(x) = x^2 sin(x). Hence find the gradient of the tangent at x = 0.', 'Calculus: differentiation'),
      make('s2', 'The random variable X has a binomial distribution with n = 10 and p = 0.3.', 'Probability: discrete random variables'),
      make('s3', 'Differentiate \\(\\log_e(x^2+1)\\) with respect to x.', 'Calculus: differentiation', { source: { year: 2021, publisher: 'MAV', label: 'MAV 2021' } }),
      make('s4', 'Evaluate the integral of 2x from 0 to 1.', 'Calculus: anti-differentiation and integration'),
    ];
    ['kSubject', 'kTopic', 'kLevel', 'kType', 'kPaper'].forEach((id) => { $(id).textContent = ''; $(id).append(new Option('', '')); $(id).value = ''; });
    const ids = (query) => { $('kSearch').value = query; return pickRows().map((row) => row.source_id).join(','); };
    check('搜索：复数和词尾变化', ids('derivatives').startsWith('s1') && ids('differentiating').includes('s3'));
    check('搜索：近义词（derivative 找到 differentiate）', ids('derivative').includes('s3'));
    check('搜索：多个词都要出现', ids('gradient tangent') === 's1');
    check('搜索：整句加引号', ids('"binomial distribution"') === 's2' && ids('"distribution binomial"') === '');
    check('搜索：来源年份和出版方', ids('MAV 2021') === 's3');
    check('搜索：公式里的文字', ids('log').includes('s3'));
    check('搜索：没有全中时给部分匹配', ids('binomial zzzz') === 's2' && pickSearch.partial);
    check('搜索：空搜索不过滤', ids('').split(',').length === 4);
    $('kSearch').value = '';
    paperState.rows = saved;
  }

  window.paperCheckReport = failures;
  console.log(failures.length ? `组卷检查失败：${failures.join('；')}` : '组卷检查全部通过');
})();
