# 错误分析：dev（`119ea78`）

- 清单 `split-2026-12-01-v4.json`；504 份 VCE 试卷，没有任何错误信号的 332 份（65.9%）。另有不参与聚类的输入：{'unsupported:sace': 22, 'non_exam:report': 22}。
- 信号都是不需要标注的结构约束或与原卷的对照，见 `tools/corpus/error_analysis.py` 开头。收益 = 影响卷数 × 严重度，用来排下一轮的优先级。

| 排名 | 错误类型 | 严重度 | 影响卷数 | 占比% | 实例数 | 收益 | 主要出版方 | 主要年代 | 格式 / 扫描 |
|---:|---|---:|---:|---:|---:|---:|---|---|---|
| 1 | PART_SUM | 2 | 109 | 21.6 | 197 | 218 | mav 26、neap 14、kilbaha 11 | pre2006 39、2016+ 36、2006-2015 30 | pdf 107、docx 2 / text 79、scan 17、unknown 11 |
| 2 | CROP_GAP | 4 | 33 | 6.5 | 33 | 132 | mav 8、tsfx 5、neap 4 | 2016+ 17、2006-2015 9、pre2006 7 | pdf 33 / text 33 |
| 3 | TOTAL_UNDER | 4 | 26 | 5.2 | 521 | 104 | mav 6、engage 5、vcaa 4 | 2006-2015 14、2016+ 12 | pdf 26 / text 15、scan 7、unknown 4 |
| 4 | NUMBER_GAP | 4 | 26 | 5.2 | 175 | 104 | mav 10、iartv 4、neap 3 | pre2006 14、2016+ 7、2006-2015 5 | pdf 26 / text 22、scan 3、unknown 1 |
| 5 | FAIL | 5 | 14 | 2.8 | 14 | 70 | ? 5、neap 3、heffernan 2 | 2016+ 9、pre2006 3、2006-2015 1 | pdf 13、docx 1 / text 11、scan 2、word 1 |
| 6 | NUMBER_DUP | 4 | 15 | 3.0 | 87 | 60 | vcaa 11、tsfx 3、mav 1 | 2016+ 9、2006-2015 5、pre2006 1 | pdf 15 / unknown 11、text 4 |
| 7 | NO_MARKS | 3 | 19 | 3.8 | 95 | 57 | mav 5、iartv 4、kilbaha 2 | pre2006 11、2006-2015 5、2016+ 3 | pdf 19 / text 15、scan 2、unknown 2 |
| 8 | TOTAL_OVER | 4 | 9 | 1.8 | 43 | 36 | tsfx 4、neap 1、tssm 1 | 2006-2015 8、2016+ 1 | pdf 9 / text 9 |
| 9 | BAD_SECTION | 3 | 3 | 0.6 | 3 | 9 | vcaa 3 | 2006-2015 3 | pdf 3 / unknown 3 |
| 10 | NO_SNAPSHOT | 3 | 3 | 0.6 | 8 | 9 | mav 2、iartv 1 | pre2006 3 | pdf 3 / text 3 |
| 11 | COVER_MISMATCH | 3 | 2 | 0.4 | 2 | 6 | vcaa 2 | 2016+ 2 | pdf 2 / unknown 2 |

### 每类的例子（文件名，可直接复现）

- **PART_SUM**：MAV/2019 MAV MathsMethods Trial Exam 1_Solns.pdf；2024/2024 QATS/16. QATS Exam 2 - 2024.pdf；2026 - Methods Exam 1.pdf；Heffernan/2013 Heffernan Exam 2.pdf；2000/[Specialist] 2000 MAV Exam 2.pdf
- **CROP_GAP**：2024/2024SM2-nht-w.pdf；MAV/1997-mav-exam-2.PDF；MAV/2018 MAV Exam 2.pdf；NEAP/1996-neap-exam-2.PDF；NEAP/1998-neap-exam-2.PDF
- **TOTAL_UNDER**：2024/2024 QATS/16. QATS Exam 2 - 2024.pdf；vcaa/mathmethods2-samp-w.pdf；Engage/2006-engage-b-exam-2.pdf；Engage/2017-engage-exam-2.pdf；TSFX/2018-unit-34-trial-exam-schools-SM-Paper-2-FINAL-SAMPLE.pdf
- **NUMBER_GAP**：iartv/1995-iartv-exam-1.PDF；iartv/2001-iartv-exam-1.PDF；MAV/1998-mav-exam-1.PDF；MAV/1999-mav-exam-1.PDF；NEAP/2002-neap-exam-1.PDF
- **FAIL**：NEAP/2001-neap-exam-2.PDF；NEAP/2002-neap-exam-2.PDF；2026 Wantirna SM Exam 1.pdf；2026 Wantirna SM Exam 2.pdf；Legac/2017-legac-exam-1.pdf
- **NUMBER_DUP**：vcaa/2011furmath1-w.pdf；vcaa/2019FM2-nht-w.pdf；vcaa/2023FM2-nht-w.pdf；vcaa/2017furmath2-w.pdf；vcaa/2019furmath2-w.pdf
- **NO_MARKS**：2008__MAV__2008 MAV Trial Exams/2008 MAV Trial Exam 1.pdf；MAV/1997-mav-exam-1.PDF；MAV/2019 MAV MathsMethods Trial Exam 1_Solns.pdf；iartv/1995-iartv-exam-1.PDF；2024/2024 QATS/16. QATS Exam 2 - 2024.pdf
- **TOTAL_OVER**：Heffernan/2009 Heffernan Exam 2.pdf；TSFX/2006 TSFX Exam 2.pdf；TSFX/2006 TSFX Exam 1.pdf；Engage/2012 Engage Exam 1.pdf；TSFX/2008 TSFX Exam 2.pdf
- **BAD_SECTION**：vcaa/2010furmath1-w.pdf；vcaa/2012furmath1-w.pdf；vcaa/2014furmath1-w.pdf
- **NO_SNAPSHOT**：MAV/1997-mav-exam-1.PDF；MAV/1999-mav-exam-1.PDF；iartv/2001-iartv-exam-1.PDF
- **COVER_MISMATCH**：vcaa/2024MM2-w.pdf；vcaa/2024specmaths2-w.pdf

### 同时出现的错误组合

- CROP_GAP+PART_SUM：12 份
- NO_MARKS+PART_SUM：6 份
- PART_SUM+TOTAL_UNDER：6 份
- NO_MARKS+NUMBER_GAP+PART_SUM：3 份
- NUMBER_DUP+NUMBER_GAP：3 份
- NUMBER_GAP+PART_SUM：3 份
- NUMBER_GAP+TOTAL_UNDER：2 份
- CROP_GAP+NUMBER_GAP+PART_SUM+TOTAL_UNDER：2 份
- CROP_GAP+PART_SUM+TOTAL_OVER：2 份
- PART_SUM+TOTAL_OVER：2 份
