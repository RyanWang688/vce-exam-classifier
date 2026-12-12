"""Replay source links privately. No inference of a new verdict from OCR."""

import json
import sys
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from prepare_oracle_iii_reviews import packet
from vce_pie.oracle.corpus import Atlas106
from vce_pie.oracle.grammar import FIELDS, SOURCE_FIELDS, counts, identity, store

ROOT = Path(__file__).resolve().parents[2]
GRAMMAR = "0f85a822712f1c5d75d629d18aca88f0516f0d794500af4d4c61d91185e2e036"
NOTES = """优化|构造目标函数|联合曲线与可行域|空间尺寸|B|共享驻点不能直接给出最优几何量|标定供后续两问，驻点不必复用|可行性及面积|只最大化高度
微分|选择法则|乘积和商|无|NONE|先识别运算层级再化简|独立|方法与代入|漏内导
复合|像集包含|开端与单调性|无|NONE|通过值域证明后再取像|复用内层像集|包含证明及边界|写闭下界
周期|读尺度|振幅与相位|无|NONE|分开分析垂直与水平|单项|参数对|以半周期代周期
密度|定位分支|分段累积|无|NONE|先比较累计质量|单项|可行分位点|未筛根
微分|局部信息|点值与斜率|无|D|选择乘积法则|单项|斜率|导数相乘
多项式|分割区域|交点与重根|无|B|辨认符号及平移不变量|交点供面积，驻点供重根|积分界与参数|有向面积替代总面积
周期|时间换元|运动区间与暂停|运行制度|A|定位端点再重设时钟|区间供均值与速率|相移全解与拼接|漏等价相移
函数|驻点分类|平坦与符号|概率再解释|C|用符号表核验局部行为|分类供变换，概率仅用原函数|符号与变换|驻点即极值
迭代|核对步数|有限循环|无|NONE|跟踪更新后的状态|单项|终止值|提前返回
指数律|指数作差|非零乘积|无|NONE|约分再验恒等|单项|等价函数|因式符号错误
二次式|判断根积|异号实根|无|NONE|用根积替代求根|单项|严格区间|只看判别式
复合|双向定义域|区间交集|无|NONE|比较可行分支|单项|最大区间|遗漏一路限制
函数运算|求交集|半开区间|无|NONE|逐端判断|单项|可行输入|把交当并
方程组|检验相容|参数奇异|无|NONE|比较增广约束|单项|全部相容参数|仅查奇异
幂函数|差商极限|零点附近|无|D|比较局部阶|单项|可导且斜率零|只看点值
积分|定向分解|共同端点|无|NONE|消去重合区间|单项|符号表达式|忽略方向
复合导数|像集约束|根式与对数|无|NONE|检验内层输出|单项|可导区间|自变量与像混同
二项|补事件|独立重复|放回抽样|NONE|识别零次事件|单项|尾概率|恰一次替代至少一次
分段|斜率拼接|接缝双约束|无|NONE|联立值和斜率|单项|接缝参数|忽略导数
逻辑|否定过强命题|连续导数|无|NONE|寻找反例|单项|必然结论|局部外推""".splitlines()


def build(grammar, bank, originals, dest):
    raw = grammar.read_bytes()
    if sha256(raw).hexdigest() != GRAMMAR:
        raise ValueError("Expected version-four private review snapshot")
    prior = json.loads(raw)
    current = deepcopy(prior)
    split = ROOT / "tools/corpus/split-2026-12-01-v4.json"
    corpus = Atlas106(split, bank)
    targets = {}
    for form in ("Exam 1", "Exam 2 / A", "Exam 2 / B"):
        remaining = [
            r
            for r in current["records"]
            if "audit" in r["cohorts"]
            and not r["mechanism"]
            and r["source"]["mode"] == form
        ]
        remaining.sort(key=lambda r: -len(r["cohorts"]))
        targets.setdefault("L", []).extend(remaining[:3])
        if form == "Exam 2 / A":
            targets["M"] = remaining[3:15]
    review = ROOT / "docs/pie/reports/ORACLE-V-review.md"
    lines = [
        line.strip("|").split("|")
        for line in review.read_text(encoding="utf8").splitlines()
        if line.startswith(("|L", "|M"))
    ]
    verdicts = {"Y": "MATCH", "X": "MISMATCH", "-": "NOT_APPLICABLE", "?": "UNKNOWN"}
    table = {
        code: (cells, reason, transfer, note)
        for (code, cells, reason, transfer), note in zip(lines, NOTES, strict=True)
    }
    totals = Counter()
    import pymupdf
    from vce_pie.oracle.reconstruction import manifest_rows, original_path

    index = manifest_rows(split)
    for prefix, rows in targets.items():
        folder = dest / prefix
        data = packet(
            [row["source"] for row in rows], corpus, split, originals, folder, prefix
        )
        (folder / "private.json").write_text(json.dumps(data), encoding="utf8")
        by_key = {identity(row["source"]): row for row in rows}
        for entry in data:
            row = by_key[identity(entry["source"])]
            code = entry["id"]
            cells, reason, transfer, note = table[code]
            for j, fig in enumerate(entry["titan"]["figures"]):
                with pymupdf.open(
                    original_path(originals, index[entry["source"]["source_sha"]])
                ) as d:
                    page = d[fig["page"] - 1]
                    y, x, b, u = fig["box_2d"]
                    w, h = page.rect.width / 1000, page.rect.height / 1000
                    page.get_pixmap(clip=pymupdf.Rect(x * w, y * h, u * w, b * h)).save(
                        folder / f"{code}-{j}.png"
                    )
            values = note.split("|")
            values[5] += "。" + reason
            values.extend(
                [
                    values[-1]
                    if row["source"]["mode"] == "Exam 2 / A"
                    else "NOT_APPLICABLE",
                    transfer,
                ]
            )
            row["mechanism"] = dict(
                zip(FIELDS, values, strict=True),
                id=code,
                tier="RESEARCH_JUDGMENT",
                visual_tier="SOURCE_CHECK",
                origin="ATLAS base106",
            )
            if row["fidelity"]:
                raise ValueError("Do not overwrite prior fidelity")
            row["fidelity"] = {
                name: {
                    "value": verdicts[v],
                    "tier": "SOURCE_CHECK",
                    "reference": code,
                    "parser": corpus.parser,
                }
                for name, v in zip(SOURCE_FIELDS, cells, strict=True)
            }
            totals.update(cells)
    current.update(schema="daedalus-mixed-research/v1", additional_parser=corpus.parser)
    store(current, dest)
    return dict(
        prior=GRAMMAR, new_parser=corpus.parser, new_fields=totals, **counts(current)
    )


if __name__ == "__main__":
    print(json.dumps(build(*map(Path, sys.argv[1:])), indent=2))
