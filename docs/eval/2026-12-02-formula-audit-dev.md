# 公式问题根因审计：dev

- 8943 道 VCE 试卷题，含公式的 7673 道；有公式问题标记的 1899 道（21.2%）。
- 类别来自解析器记录问题的检测点（见 `tools/corpus/formula_audit.py` 的 DETECTORS），外加解析器自己不查的 LaTeX 结构损坏（花括号、分隔符、替换字符）。
- 这些是**检测信号**，不等于确认的错误；每类的真实错误率见下方人工抽查。

| 类别 | 题数 | 含义 | 严重度 | 文字来源 | 格式 | 年代 | 主要出版方 |
|---|---:|---|---:|---|---|---|---|
| fraction_structure_lost | 691 | unused short horizontal rule with glyphs above and below: a fraction bar not built into \frac (heuristic) | 4 | text-layer 423、ocr 253、mixed 15 | pdf 691 | 2006-2015 278、2016+ 267、pre2006 115 | mav 177、neap 120、vcaa 104 |
| ocr_image_formula | 636 | formula rebuilt from OCR glyphs of an image / outline page | 3 | ocr 600、mixed 36 | pdf 636 | 2006-2015 265、2016+ 157、pre2006 146 | vcaa 165、engage 100、neap 98 |
| script_structure_uncertain | 437 | superscript / subscript glyph with no unicode mapping: script placement guessed | 4 | ocr 298、text-layer 127、mixed 12 | pdf 437 | 2006-2015 179、2016+ 115、pre2006 98 | neap 111、vcaa 65、mav 56 |
| ocr_no_math_structure | 402 | scan path: OCR text only, no formula structure at all | 3 | ocr 224、text-layer 154、mixed 24 | pdf 402 | pre2006 177、2016+ 143、2006-2015 71 | mav 115、neap 83、iartv 42 |
| glyph_mapping_error | 290 | PDF font glyph without a unicode mapping (custom math font / encoding) | 4 | text-layer 273、mixed 17 | pdf 290 | 2006-2015 158、2016+ 114、unknown 12 | neap 89、vcaa 65、mav 55 |
| latex_replacement_glyph | 289 | parser output LaTeX damaged (checked independently of the parser) | 4 | text-layer 273、mixed 16 | pdf 289 | 2006-2015 157、2016+ 114、unknown 12 | neap 89、vcaa 64、mav 55 |
| latex_unbalanced_brace | 138 | parser output LaTeX damaged (checked independently of the parser) | 4 | ocr 93、text-layer 36、docx 7 | pdf 131、docx 7 | 2016+ 62、2006-2015 32、pre2006 32 | vcaa 30、neap 16、tssm 15 |
| vertical_bar_structure | 134 | unused vertical rule: |x|, Pr(A|B), determinant or evaluation bar not recognised | 3 | ocr 81、text-layer 48、mixed 5 | pdf 134 | 2006-2015 59、pre2006 33、2016+ 27 | neap 29、vcaa 26、mav 21 |
| latex_serialisation_error | 130 | the produced LaTeX does not render (KaTeX) | 4 | text-layer 74、ocr 55、mixed 1 | pdf 130 | 2006-2015 68、2016+ 33、unknown 19 | mav 66、exampro 19、neap 16 |
| delimiter_pairing | 103 | stretched bracket pieces could not be paired (matrices, piecewise, large brackets) | 3 | text-layer 92、ocr 11 | pdf 103 | 2006-2015 65、2016+ 29、pre2006 6 | mav 46、neap 26、vcaa 17 |
| radical_extent_uncertain | 37 | radical sign found but its extent is uncertain (\surd kept) | 4 | ocr 27、text-layer 9、mixed 1 | pdf 37 | pre2006 16、2016+ 8、unknown 7 | exampro 7、mav 6、neap 6 |
| not_a_formula_problem | 26 | question number was inferred: a structure note stored among formula problems | 0 | ocr 24、mixed 2 | pdf 26 | 2006-2015 11、unknown 8、pre2006 7 | vcaa 11、exampro 8、mav 5 |
| latex_unbalanced_delimiters | 1 | parser output LaTeX damaged (checked independently of the parser) | 4 | ocr 1 | pdf 1 | 2016+ 1 | vcaa 1 |

### 常见组合

- glyph_mapping_error+latex_replacement_glyph：199
- ocr_image_formula+script_structure_uncertain：86
- fraction_structure_lost+ocr_image_formula+script_structure_uncertain：79
- fraction_structure_lost+ocr_image_formula：64
- fraction_structure_lost+glyph_mapping_error+latex_replacement_glyph：50
- fraction_structure_lost+latex_serialisation_error：41
- fraction_structure_lost+ocr_image_formula+script_structure_uncertain+vertical_bar_structure：21
- fraction_structure_lost+ocr_image_formula+script_structure_uncertain+latex_unbalanced_brace：20
