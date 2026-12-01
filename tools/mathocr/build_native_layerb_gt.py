import json, sys, hashlib

ROOT = "D:/workshop/vce-exam-classifier/tmp-fixtures/corpus/"
FHS = "FHS/2022/2022 MM Units 3&4 Exam 2 (MAV).pdf"
M12 = "2012/MAV/2012 MAV Trial Exam 2.pdf"
H09 = "Heffernan/2009 (CAS) Heffernan Trial Exam 2.pdf"
M02 = "2002/[Specialist] 2002 MAV Exam 1.pdf"
N19 = "2019/NEAP/2019-neap-exam-2.pdf"
split = {p["rel"]: p for p in json.load(open("D:/workshop/vce-exam-classifier/tools/corpus/split-2026-12-01-v4.json", encoding="utf-8"))["papers"]}
inputs = {FHS: "native PDF, clean Times maths", M12: "native PDF, MathType", H09: "native PDF, MathType matrices",
          M02: "native PDF, tilde vectors and conjugates", N19: "native PDF, broken font encoding (fraction bars as dashes, radical lost)"}
papers = {}
for rel, note in inputs.items():
    p = split[rel]
    assert p["set"] == "dev", rel
    sha = hashlib.sha256(open(ROOT + rel, "rb").read()).hexdigest()
    assert sha == p["sha"], rel
    papers[rel] = {"base": "corpus", "sha256": sha, "set": "dev", "input": note}

# (item, paper, page, box@150dpi, reference LaTeX, kind)
rows = [
    ("fhs22q9_A", FHS, 6, (104, 168, 119, 194), r"A", "inline-var"),
    ("fhs22q9_B", FHS, 6, (160, 168, 175, 194), r"B", "inline-var"),
    ("fhs22q9_p1", FHS, 6, (466, 150, 597, 210), r"\Pr(A|B)=\frac{1}{2}", "fraction,probability"),
    ("fhs22q9_p2", FHS, 6, (642, 150, 795, 210), r"\Pr(A'\cap B')=\frac{1}{5}", "fraction,probability,prime"),
    ("fhs22q9_p3", FHS, 6, (845, 163, 955, 200), r"\Pr(A\cap B')", "probability,prime"),
    ("fhs22q9_oA", FHS, 6, (150, 240, 182, 298), r"\frac{3}{10}", "fraction"),
    ("fhs22q9_oB", FHS, 6, (150, 302, 172, 360), r"\frac{1}{5}", "fraction"),
    ("fhs22q9_oC", FHS, 6, (150, 365, 172, 422), r"\frac{2}{5}", "fraction"),
    ("fhs22q9_oD", FHS, 6, (150, 428, 172, 488), r"\frac{3}{5}", "fraction"),
    ("fhs22q9_oE", FHS, 6, (150, 492, 172, 550), r"\frac{1}{2}", "fraction"),
    ("fhs22q10_f", FHS, 6, (145, 603, 190, 630), r"f(x)", "inline"),
    ("fhs22q10_pdf", FHS, 6, (420, 660, 668, 752), r"f(x)=\begin{cases}\frac{x}{2}+k,&0\le x\le k\\0,&\text{otherwise}\end{cases}", "piecewise,fraction"),
    ("fhs22q10_k", FHS, 6, (748, 690, 815, 718), r"k\in R^{+}", "relation"),
    ("fhs22q10_f2", FHS, 6, (242, 778, 293, 805), r"f(x)", "inline"),
    ("fhs22q10_oA", FHS, 6, (150, 838, 213, 860), r"0.4915", "number"),
    ("fhs22q10_oB", FHS, 6, (150, 864, 180, 886), r"0.5", "number"),
    ("fhs22q10_oC", FHS, 6, (150, 895, 207, 952), r"\frac{16\sqrt{5}}{75}", "fraction,radical"),
    ("fhs22q10_oD", FHS, 6, (150, 955, 265, 1020), r"\frac{\sqrt{130}-4\sqrt{5}}{5}", "fraction,radical"),
    ("fhs22q10_oE", FHS, 6, (150, 1024, 190, 1046), r"1.34", "number"),
    ("mav12q9_z", M12, 5, (155, 150, 250, 176), r"z=a+bi", "complex"),
    ("mav12q9_a", M12, 5, (332, 150, 345, 176), r"a", "inline-var"),
    ("mav12q9_b", M12, 5, (392, 150, 406, 176), r"b", "inline-var"),
    ("mav12q9_oA", M12, 5, (165, 208, 218, 236), r"\overline{z}+z", "conjugate"),
    ("mav12q9_oB", M12, 5, (165, 238, 210, 268), r"z^{-1}\overline{z}", "conjugate,exponent"),
    ("mav12q9_oC", M12, 5, (165, 270, 210, 298), r"z^{-1}z", "exponent"),
    ("mav12q9_oD", M12, 5, (165, 302, 232, 334), r"\mathrm{Im}(z)", "function"),
    ("mav12q9_oE", M12, 5, (165, 340, 198, 368), r"\overline{z}z", "conjugate"),
    ("mav12q10_u", M12, 5, (142, 465, 258, 496), r"u=\sqrt{3}-3i", "radical,complex"),
    ("mav12q10_arg", M12, 5, (322, 462, 410, 502), r"\mathrm{Arg}(u^{5})", "function,exponent"),
    ("mav12q10_oA", M12, 5, (165, 512, 190, 570), r"\frac{\pi}{3}", "fraction"),
    ("mav12q10_oB", M12, 5, (165, 578, 206, 636), r"-\frac{\pi}{3}", "fraction,sign"),
    ("mav12q10_oC", M12, 5, (165, 643, 190, 700), r"\frac{\pi}{6}", "fraction"),
    ("mav12q10_oD", M12, 5, (165, 705, 216, 763), r"-\frac{5\pi}{3}", "fraction,sign"),
    ("mav12q10_oE", M12, 5, (165, 770, 200, 830), r"\frac{5\pi}{6}", "fraction"),
    ("mav12q11_w", M12, 5, (582, 940, 596, 963), r"w", "inline-var"),
    ("mav12q11_root", M12, 5, (632, 918, 742, 986), r"\sqrt{3}\mathrm{cis}\left(\frac{\pi}{15}\right)", "radical,fraction,cis"),
    ("mav12q11_wbar", M12, 5, (812, 935, 836, 963), r"\overline{w}", "conjugate"),
    ("mav12q11_oA", M12, 5, (165, 995, 271, 1056), r"9\mathrm{cis}\left(\frac{2\pi}{5}\right)", "fraction,cis"),
    ("mav12q11_oB", M12, 5, (165, 1063, 288, 1128), r"9\mathrm{cis}\left(-\frac{2\pi}{5}\right)", "fraction,cis,sign"),
    ("mav12q11_oC", M12, 5, (165, 1133, 303, 1199), r"\sqrt{3}\mathrm{cis}\left(-\frac{2\pi}{15}\right)", "radical,fraction,cis,sign"),
    ("mav12q11_oD", M12, 5, (165, 1203, 291, 1271), r"-27\mathrm{cis}\left(\frac{\pi}{15}\right)", "fraction,cis,sign"),
    ("mav12q11_oE", M12, 5, (165, 1275, 301, 1341), r"27\mathrm{cis}\left(-\frac{2\pi}{5}\right)", "fraction,cis,sign"),
    ("hef09q13_T", H09, 6, (338, 203, 448, 233), r"T:R^{2}\to R^{2}", "mapping"),
    ("hef09q13_mat", H09, 6, (155, 262, 436, 333), r"T\left(\begin{bmatrix}x\\y\end{bmatrix}\right)=\begin{bmatrix}-1&0\\0&4\end{bmatrix}\begin{bmatrix}x\\y\end{bmatrix}+\begin{bmatrix}2\\-3\end{bmatrix}", "matrix"),
    ("hef09q13_curve", H09, 6, (505, 363, 593, 393), r"y=x^{2}+1", "exponent"),
    ("hef09q13_oA", H09, 6, (230, 420, 323, 481), r"y=\frac{x^{2}+1}{4}", "fraction"),
    ("hef09q13_oB", H09, 6, (230, 478, 371, 539), r"y=\frac{(x-2)^{2}}{4}-1", "fraction"),
    ("hef09q13_oC", H09, 6, (230, 538, 396, 596), r"y=\frac{1}{16}(2-x)^{2}-2", "fraction"),
    ("hef09q13_oD", H09, 6, (230, 596, 383, 623), r"y=4(2-x)^{2}-2", "exponent"),
    ("hef09q13_oE", H09, 6, (230, 627, 379, 655), r"y=4(2-x)^{2}+1", "exponent"),
    ("hef09q14_rate", H09, 6, (703, 793, 801, 819), r"5\mathrm{cm}^{3}/\mathrm{hour}", "unit"),
    ("hef09q14_oA", H09, 6, (230, 874, 291, 939), r"\frac{15}{4\pi r^{3}}", "fraction"),
    ("hef09q14_oB", H09, 6, (230, 942, 291, 1004), r"\frac{5}{4\pi r^{2}}", "fraction"),
    ("hef09q14_oC", H09, 6, (230, 1009, 301, 1071), r"\frac{1}{20\pi r^{2}}", "fraction"),
    ("hef09q14_oD", H09, 6, (230, 1074, 291, 1136), r"\frac{500\pi}{3}", "fraction"),
    ("hef09q14_oE", H09, 6, (230, 1139, 296, 1169), r"20\pi r^{2}", "exponent"),
    ("mav02q9_z", M02, 4, (112, 160, 241, 218), r"z=2\mathrm{cis}\left(\frac{\pi}{7}\right)", "fraction,cis"),
    ("mav02q9_zbar", M02, 4, (314, 168, 353, 202), r"\overline{z}=", "conjugate"),
    ("mav02q9_oA", M02, 4, (208, 242, 323, 301), r"\frac{1}{2}\mathrm{cis}\left(-\frac{\pi}{7}\right)", "fraction,cis,sign"),
    ("mav02q9_oB", M02, 4, (208, 327, 303, 386), r"\frac{1}{2}\mathrm{cis}\left(\frac{\pi}{7}\right)", "fraction,cis"),
    ("mav02q9_oC", M02, 4, (208, 409, 329, 469), r"-2\mathrm{cis}\left(-\frac{\pi}{7}\right)", "fraction,cis,sign"),
    ("mav02q9_oD", M02, 4, (208, 494, 314, 553), r"2\mathrm{cis}\left(-\frac{\pi}{7}\right)", "fraction,cis,sign"),
    ("mav02q9_oE", M02, 4, (208, 579, 311, 638), r"-2\mathrm{cis}\left(\frac{\pi}{7}\right)", "fraction,cis,sign"),
    ("mav02q10_r", M02, 4, (311, 797, 349, 840), r"\underset{\sim}{r}(t)", "vector"),
    ("mav02q10_t", M02, 4, (694, 800, 706, 826), r"t", "inline-var"),
    ("mav02q10_rt", M02, 4, (832, 783, 1090, 850), r"\underset{\sim}{r}(t)=3e^{-t}\underset{\sim}{i}+\frac{3}{2}\cos(2t)\underset{\sim}{j}", "vector,fraction,exponent"),
    ("mav02q10_t0", M02, 4, (487, 852, 536, 879), r"t=0", "inline"),
    ("mav02q10_oA", M02, 4, (208, 911, 259, 969), r"\frac{3\sqrt{5}}{2}", "fraction,radical"),
    ("mav02q10_oB", M02, 4, (208, 984, 254, 1013), r"3\sqrt{2}", "radical"),
    ("mav02q10_oC", M02, 4, (209, 1031, 229, 1056), r"9", "number"),
    ("mav02q10_oD", M02, 4, (209, 1079, 229, 1103), r"3", "number"),
    ("mav02q10_oE", M02, 4, (208, 1132, 229, 1189), r"\frac{9}{2}", "fraction"),
    ("neap19q6_1z", N19, 4, (317, 180, 361, 206), r"1+z", "inline"),
    ("neap19q6_z", N19, 4, (434, 180, 529, 206), r"z=\mathrm{cis}(\theta)", "cis"),
    ("neap19q6_oA", N19, 4, (177, 219, 363, 271), r"2\cos\left(\frac{\theta}{2}\right)\left(\mathrm{cis}\left(\frac{\theta}{2}\right)\right)", "fraction,trig,cis"),
    ("neap19q6_oB", N19, 4, (177, 298, 336, 326), r"2\cos(\theta)(\mathrm{cis}(\theta))", "trig,cis"),
    ("neap19q6_oC", N19, 4, (177, 352, 349, 403), r"2\cos\left(\frac{\theta}{2}\right)(\mathrm{cis}(\theta))", "fraction,trig,cis"),
    ("neap19q6_oD", N19, 4, (177, 419, 359, 471), r"2\sin\left(\frac{\theta}{2}\right)\left(\mathrm{cis}\left(\frac{\theta}{2}\right)\right)", "fraction,trig,cis"),
    ("neap19q6_oE", N19, 4, (177, 498, 378, 526), r"(1+\cos(\theta))(\mathrm{cis}(\theta))", "trig,cis"),
    ("neap19q7_stem", N19, 4, (380, 592, 533, 656), r"\int x^{2}\sqrt{2x^{3}+1}dx", "integral,radical,broken-font"),
    ("neap19q7_oA", N19, 4, (177, 654, 271, 716), r"\frac{1}{6}\int\sqrt{u}du", "integral,fraction,radical,broken-font"),
    ("neap19q7_oB", N19, 4, (177, 731, 271, 793), r"6\int\sqrt{u}du", "integral,radical,broken-font"),
    ("neap19q7_oC", N19, 4, (177, 808, 256, 869), r"\frac{1}{6}\int u\,du", "integral,fraction,broken-font"),
    ("neap19q7_oD", N19, 4, (177, 884, 259, 946), r"\int\sqrt{u}du", "integral,radical,broken-font"),
    ("neap19q7_oE", N19, 4, (177, 947, 266, 1026), r"6\int u^{\frac{3}{2}}du", "integral,fraction,exponent,broken-font"),
]
regions = {  # question regions (150 dpi) inside which every formula is annotated: precision is measured inside them
    f"{FHS}#6": [(95, 145, 1100, 560), (95, 598, 1100, 1050)],
    f"{M12}#5": [(110, 145, 1100, 375), (110, 460, 1100, 835), (110, 915, 1100, 1345)],
    f"{H09}#6": [(145, 200, 900, 660), (145, 790, 900, 1175)],
    f"{M02}#4": [(85, 160, 600, 645), (85, 783, 1160, 1195)],
    f"{N19}#4": [(110, 175, 700, 530), (110, 590, 750, 1030)],
}
gt = {
    "name": "native-PDF Layer B reference (fresh dev pages, not used for any earlier scorer or parser development)",
    "created": "2026-12-02", "split": "v4 dev only", "scorer_frozen_before_annotation": "v2.2 e32067e9",
    "method": "boxes chosen by hand on 150-dpi grid pages; reference LaTeX written by a person from the page image, not from any text layer or parser output; every formula inside each listed question region is annotated (exhaustive), so detections there that match nothing are false positives",
    "box_dpi": 150, "roots": {"corpus": "tmp-fixtures/corpus"}, "papers": papers,
    "items": {r[0]: r[4] for r in rows}, "groups": {r[0]: r[0].split("_")[0] for r in rows}, "kinds": {r[0]: r[5] for r in rows},
    "sources": {r[0]: {"paper": r[1], "page": r[2], "box": list(r[3])} for r in rows},
    "regions": {k: [list(b) for b in v] for k, v in regions.items()},
}
json.dump(gt, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(len(rows), "items", len(set(gt["groups"].values())), "groups", len(papers), "papers")

# Human adjudication (2026-12-02): items the frozen scorer v2.2 marks wrong that a person confirmed, by looking at
# the page and the prediction, to be the same mathematics in another spelling. Listed per route; the scorer is not changed.
ADJ = {
    "\operatorname*{Pr} is the upright Pr of the page (the * only changes limit placement); the starred form also makes the scorer see a spurious * operator": ["fhs22q9_p1", "fhs22q9_p2", "fhs22q9_p3"],
    "\left[\begin{array}{c}...\end{array}\right] is the same column vector / matrix as bmatrix (rows, columns and entries identical)": ["hef09q13_mat"],
}
gt["adjudication"] = {it: {route: {"correct": True, "reason": reason} for route in ("mfr_oracle", "mfr_layerB", "mfr_layerB_trim")} for reason, its in ADJ.items() for it in its}
gt["adjudication_not_granted"] = {"fhs22q10_pdf": "prediction drops the & column separators of cases (value and condition in one cell): a 2D-structure difference, kept as wrong"}
json.dump(gt, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, indent=1)
