# 训练语料：批量切题和离线题库

用一大批本地试卷（各出版方的模拟卷、答案、考试报告）批量跑算法模式，统计切题效果，并把结果做成可以导入的离线题库。试卷有版权，**原文件、切出的题、生成的题库都不进仓库**，只放在本机。

## 步骤

1. **清点文件**：`python -I inventory.py <语料目录> inventory.json`，按文件名粗分试卷 / 答案 / 公式表和科目。
2. **去重**：`python -I dedupe.py <语料目录> inventory.json exams.json`，同样内容的文件只留一份。
3. **跑卷清单**：`python -I make_list.py exams.json ../../tmp-fixtures/corpus-list.json`，去掉考试报告、封面、答题卡、化学卷等。
4. **语料里的压缩包**：`python -I extract_nested_zips.py <语料目录> inventory.json <新的空目录> --extract` 解到单独的目录（只取 pdf / doc / docx，只用文件名本身，防止路径跳出）。再用 `list_nested.py` 把其中的新试卷加进跑卷清单。
5. **让页面能读到文件**：在 `tmp-fixtures/` 下建目录联接 `corpus` 指向语料目录、`nested` 指向第 4 步的目录（`mklink /J`）。
6. **接收结果**：`python -I ../../tests/classification/receive_many.py <输出目录>`（端口 8622）。
7. **批量跑**：打开页面，在控制台加载 `corpus-run.js`，运行 `__corpusRun({})`。每份卷子用算法模式分析，题目记录、裁图、配图和统计写到输出目录，不进浏览器题库。页面要在前台，后台标签页会被浏览器限速。`corpus-try.js` 的 `__try(路径)` 用当前代码试单份卷子，不写任何东西。
8. **看效果**：`python -I score.py <输出目录> -v`。2006 年以后的卷子按卷面总分核对（Exam 1 = 40 分，Exam 2 = 80 分），老卷和 SACE 只统计不核对。
9. **做离线题库**：`python -I build_offline_bank.py <语料目录> <压缩包目录> <输出目录> <题库目录>`。

## 离线题库里有什么

- 每个不重复的试卷、答案、考试报告文件都是一条试卷记录，带原文件，按科目、单元、年份、出版方、第几卷、类型（试卷 / 答案 / 考试报告）分类。切不出题的老卷、Word 97 的 .doc 也在，`meta.parse_status` 写明原因（`ok`、`no-questions`、`unsupported`、`not-run`）。
- 答案和考试报告按出版方、年份、第几卷、科目找到对应的试卷，作为试卷的附件（`attachments`）；有几份候选时按文件名最接近的，分不出来就单独成一条。
- 切出的题和裁图、配图原样并入。
- 输出 `bank/`（`bank.json` + `assets/`）、按约 300MB 分好的 `vce-offline-bank-NN-of-MM.zip`（每个都是完整的题库文件，在页面上“导入题库”逐个导入，按修改时间合并）和 `catalog.csv` 目录清单。
- 迁到 Wix 时同样逐个导入。
