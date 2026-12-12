"""Local Methods authoring. No persistent student data or outbound services."""

import base64
import json
import re
import subprocess
from collections import OrderedDict
from fractions import Fraction
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pymupdf
from daedalus_run import visible_budget
from vce_pie.oracle import (
    density_page,
    draw_page,
    genesis,
    harmonics,
    sampling_page,
    trace_space,
)
from vce_pie.oracle.daedalus import issue, plan
from vce_pie.oracle.sampling_lab import invisible

TOPICS = {
    "intention": "从目标推导",
    "evidence": "概率与信息充分性",
    "inquiry": "信息充分性",
    "piecewise": "分段",
    "composition": "复合函数",
    "density": "密度",
    "motion": "运动",
    "optimisation": "优化",
    "inverse": "反函数",
    "rational": "有理函数",
    "logarithm": "对数",
    "tangent": "切线",
    "chain-rule": "链式",
    "polynomial": "多项式",
    "exponential": "指数",
    "periodic": "周期",
    "probability": "条件概率",
    "binomial": "二项",
    "range": "值域",
    "domain": "定义域",
    "graph": "图像选择",
    "logic": "逻辑",
    "derivative": "导数",
    "parameter": "参数范围",
}
FORMS = {
    "G": "intention",
    "X": "evidence",
    "R": "inquiry",
    "B": "piecewise density motion optimisation inverse polynomial periodic composition binomial",
    "E1": "inverse rational logarithm tangent chain-rule polynomial exponential periodic binomial",
    "A": "range parameter derivative graph probability logic domain optimisation binomial periodic",
}
CONTEXT = {"probability", "binomial", "density", "motion", "piecewise", "optimisation"}


# Required operations filter admissible structures before diagram and number choices.
CAPABILITIES = {
    "binomial": {"probability", "decision", "parameter"},
    "piecewise": {"integral", "parameter", "decision", "rate"},
    "density": {"integral", "parameter", "probability"},
    "motion": {"integral", "rate", "decision", "parameter"},
    "optimisation": {"decision", "gradient", "area"},
    "inverse": {"inverse", "gradient", "decision"},
    "polynomial": {"gradient", "decision"},
    "periodic": {"period", "decision"},
    "composition": {"gradient", "decision", "composition"},
}
OPERATIONS = {
    "integral": "积分|integral",
    "parameter": "参数求解|求参数|solve for",
    "decision": "决策|最坏|worst case",
    "rate": "变化率|速率|rate of change",
    "probability": "概率|probability",
    "gradient": "导数|gradient|derivative",
    "area": "面积|area",
    "inverse": "反函数|inverse",
    "period": "周期|period",
    "composition": "复合|composition",
}


def resolve(form, topic, text, goal, seed):
    available = FORMS[form].split()
    wanted = {
        t
        for t in available
        if TOPICS[t] in text
        or re.search(r"\b" + re.escape(t) + r"\b", text)
        and (t != "graph" or "graph choice" in text)
    }
    if goal:
        wanted.add("piecewise")
    if form == "B":
        operations = {k for k, p in OPERATIONS.items() if re.search(p, text)}
        feasible = [t for t in available if operations <= CAPABILITIES[t]]
    else:
        feasible = available
        operations = set()
    if topic != "auto":
        wanted.add(topic)
    if len(wanted) > 1 or wanted and not wanted.issubset(feasible) or not feasible:
        raise ValueError("没有同时满足所选模型和已识别约束的路径。")
    selected = next(iter(wanted)) if wanted else feasible[seed % len(feasible)]
    return selected, sorted(operations)


def check_brief(text, form, topic, figure):
    # Consume the entire controlled language. No unmatched modifiers or negations.
    tokens = [
        re.escape(TOPICS[topic]),
        re.escape(topic),
        r"\d+\s*(?:个?小问|parts?|分|marks?)",
        r"section\s*[ab]",
        r"exam\s*1",
        r"[\s，,。；;、]+",
        "结合",
        "和",
        "需要",
        "请生成",
    ]
    if form == "B":
        tokens.extend(OPERATIONS[k] for k in sorted(CAPABILITIES[topic]))
    if topic == "piecewise":
        tokens.extend(["储备|reserve", "容量|capacity", "溢出|spill"])
    tokens.append(r"图像|图表|graph" if figure else r"不要图像|无图像|无图|no graph")
    pattern = re.compile("|".join(sorted(tokens, key=len, reverse=True)))
    while text:
        match = pattern.match(text)
        if not match:
            raise ValueError("无法确认全部约束，未解析的内容从这里开始 " + text[:48])
        text = text[match.end() :]


def investigate(text, degree, seed):
    match = re.fullmatch(
        r"用(函数值|斜率|积分)(?:和(函数值|斜率|积分))?确定(原点斜率|原点函数值|对称区间积分)",
        text,
    )
    if not match or match[1] == match[2]:
        raise ValueError(
            "用一或两类初始信息（函数值、斜率、积分）确定原点斜率、原点函数值或对称区间积分。"
        )
    kinds = {"函数值": "f", "斜率": "f'", "积分": "I"}
    targets = {
        "原点斜率": ("f'", 0),
        "原点函数值": ("f", 0),
        "对称区间积分": ("I", -2, 2),
    }
    channels = [kinds[v] for v in (match[1], match[2]) if v]
    q = genesis.design(degree, targets[match[3]], channels, seed, inverse=True)
    student, teacher, report = genesis.issue(q)
    return preview(
        {
            "matched": [text, f"逐条删去 {len(report['deletions'])} 项均有反例"],
            "level": "信息充分性研究",
        },
        (student, teacher),
    )


READINGS = {"半秒速度": "velocity", "半秒位置": "position", "首秒平均位置": "mean"}


proof_pages = OrderedDict()


def review_proof(token, method, working, answer, pair):
    from vce_pie.oracle.logos_verify import assess

    if token not in proof_pages:
        raise ValueError("此题已过期，请重新生成。")
    return assess(proof_pages[token], method, working, answer, pair)


def from_intent(brief, seed):
    """Only accept fully consumed goals. No inference of unsupported modifiers."""
    if type(seed) is not int or not 0 <= seed < 1000000:
        raise ValueError("种子超出范围。")
    text = brief.strip().removesuffix("。")
    if re.match(r"让学生(?:判断|解释)导数相同", text):
        from vce_pie.oracle.logos import acquire
        from vce_pie.oracle.logos_design import parse, publish

        k = parse(text)
        try:
            student, teacher, _ = publish(acquire(), seed, k)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("CC1 验证未通过，已停止。") from exc
        token = sha256(student).hexdigest()
        proof_pages[token] = student
        proof_pages.move_to_end(token)
        if len(proof_pages) > 8:
            proof_pages.popitem(last=False)
        return preview(
            {
                "proof": token,
                "level": "比较函数 · 4 问 11 分",
                "matched": [
                    "公式页规则组合",
                    "学生卷独立展开复算",
                    "研究评分建议 · 待教师复核",
                ],
            },
            (student, teacher),
        )
    if text.startswith("让学生判断哪些观测足以确定总路程"):
        from vce_pie.oracle.motion_transfer import parse, publish

        stages, total = parse(text)
        student, teacher, result = publish(seed, stages, total)
        priority = tuple(sorted(result["marks"]))
        review = (
            "分值与后问优先顺序一致，仍待教师评审"
            if result["marks"] == priority
            else "分值与后问优先规则有分歧，请复核平均速度与路程的过程分"
        )
        return preview(
            {
                "level": f"运动与观测 · {stages} 段 · 5 问 {total} 分",
                "matched": [
                    "早期 Dev 卷估计分值倾向",
                    review,
                    "图像及三项测量逐项复算",
                    "课堂研究稿 · 原创性待审",
                ],
            },
            (student, teacher),
        )
    if text.startswith(
        ("设计一份信息", "让学生区分个例", "考查哪些条件", "让学生找出最少")
    ):
        from vce_pie.oracle.portfolio import feedback, interpret
        from vce_pie.oracle.portfolio_pdf import build

        student, teacher, reports, total, minutes = build(interpret(text), seed)
        choices = ("", "A", "B", "C", "AB", "AC", "BC", "ABC")
        return preview(
            {
                "level": f"课堂测验 · {total} 分 · 预计 {minutes} 分钟",
                "matched": ["整卷逐页复算", "难度与时长待试测", "原创性待审"],
                "challenges": [{k: feedback(r, k) for k in choices} for r in reports],
            },
            (student, teacher),
        )
    request = re.fullmatch(
        r"(?:用|保持)?相同的均值和方差构造不同的累计概率(?:，保留采样点(\d{1,2}/[1-9]\d?(?:、\d{1,2}/[1-9]\d?){0,7}))?",
        text,
    )
    if request:
        sites = tuple(map(Fraction, request[1].split("、"))) if request[1] else ()
        student, teacher, record = density_page.publish(seed, sites)
        if record["cdf"] == record["alternative"]:
            raise ArithmeticError("图形信息不充分。")
        return preview(
            {
                "level": "概率密度 · 5 问 12 分",
                "matched": ["均值和方差不变", "已复算两条曲线", *map(str, sites)],
            },
            (student, teacher),
        )
    if text.startswith("用") and ("确定原点" in text or "确定对称区间积分" in text):
        return investigate(text, 3, seed)
    if text.endswith("概率是否唯一"):
        return author(
            {
                "form": "X",
                "topic": "evidence",
                "brief": text,
                "seed": seed,
                "parts": 4,
                "marks": 12,
                "figure": True,
                "context": True,
                "difficulty": "auto",
            }
        )
    labels = "|".join(READINGS)
    match = re.fullmatch(
        rf"(?:让学生)?(?:用运动图)?(?:研究|判断)({labels})能否唯一确定(?:[，,]保留({labels})(?:和({labels}))?)?",
        text,
    )
    if match:
        keys = [k for k in match.groups() if k]
        if len(set(keys)) != len(keys):
            raise ValueError("目标量不能同时作为保留条件，条件也不能重复。")
        label = keys[0]
        extra = tuple(READINGS[k] for k in keys[1:])
    elif text in (
        "研究采样能否确定运动",
        "用运动图设计反例",
        "让学生区分离散观测和连续运动",
    ):
        # Prefer an objective requiring multiple frequencies even before added constraints.
        label = max(READINGS, key=lambda k: invisible(READINGS[k])[1])
        extra = tuple(v for k, v in READINGS.items() if k != label)
    else:
        raise ValueError(
            "目标未完整解析。请按示例描述运动、函数或抽样目标，暂不支持额外限定。"
        )
    goal = READINGS[label]
    student, teacher, report = sampling_page.publish(seed, goal, extra)
    retained = [k for k, v in READINGS.items() if v in extra]
    return preview(
        {
            "level": "运动探究 · 4 问 13 分",
            "matched": [
                label,
                "保留整秒速度",
                *retained,
                f"{len(report['deletions'])} 个图中观测均影响答案",
            ],
            "claim": {"goal": goal, "extra": extra},
        },
        (student, teacher),
    )


def critique(payload):
    goal, extra = payload["goal"], payload["extra"]
    if (
        goal not in READINGS.values()
        or not isinstance(extra, list)
        or len(extra) > 2
        or any(g not in READINGS.values() or g == goal for g in extra)
    ):
        raise ValueError("请重新生成。")
    state, message = harmonics.check_mode(payload["expression"], goal, extra)
    if state == "witness":
        message = f"反例成立。保留全部要求，目标变化量为 {message}。"
    return {"state": state, "message": message}


def author(payload):
    text = payload.get("brief", "").strip().lower()
    form = payload["form"]
    topic = payload["topic"]
    if topic != "auto" and topic not in FORMS[form].split():
        raise ValueError("当前卷式不支持这个主题。")
    parts, marks, seed = (int(payload[k]) for k in ("parts", "marks", "seed"))
    height = int(payload["parameter"]) if payload.get("parameter") else None
    figure = payload["figure"]
    if type(figure) is not bool or not 0 <= seed < 1000000:
        raise ValueError("请检查图像开关和版本号。")
    if form == "X":
        if (
            topic != "evidence"
            or parts not in (2, 3, 4)
            or marks != parts * 3
            or payload["difficulty"] != "auto"
        ):
            raise ValueError("研究模式支持 2 至 4 问，每问 3 分，难度待校准。")
        request = re.fullmatch(
            r"(?:让学生)?(?:用(有放回|无放回)抽样)?(?:抽([23])张)?判断(和|积|极差)?概率是否唯一",
            text,
        )
        if not request:
            raise ValueError(
                "可输入“判断概率是否唯一”，也可指定有放回或无放回抽样及和、积、极差。"
            )
        goal = {None: None, "和": "S", "积": "P", "极差": "R"}[request[3]]
        if height is not None and height not in range(7, 16):
            raise ValueError("卡片总数限 7–15。")
        for k in (int(request[2]),) if request[2] else (2, 3):
            for replace in (True, False):
                if request[1] and (request[1] == "有放回") != replace:
                    continue
                try:
                    student, teacher, proof = draw_page.publish(
                        10 if height is None else height,
                        k,
                        replace,
                        goal,
                        seed,
                        parts,
                        figure,
                    )
                except ValueError as exc:
                    if str(exc) not in (
                        "No irreducible plan",
                        "No visual countermodel",
                        "Sparse axis",
                    ):
                        raise
                    continue
                return preview(
                    {
                        "matched": [
                            text,
                            f"抽取 {k} 张",
                            "有放回" if replace else "无放回",
                            f"{len(proof['deletions'])} 个删条件反例",
                            "已核对选点必要性" if figure else "文字条件",
                        ],
                        "level": "抽卡实验",
                        "experiment": {
                            "counts": proof["initial"],
                            "k": k,
                            "replace": replace,
                            "event": proof["events"][2],
                        },
                    },
                    (student, teacher),
                )
        raise ValueError("当前卡片总数下没有找到通过必要性检查的方案。")
    if form == "R":
        if (topic, parts, marks, figure, payload["context"], payload["difficulty"]) != (
            "inquiry",
            3,
            9,
            False,
            False,
            "auto",
        ):
            raise ValueError("信息充分性研究限 3 问 9 分，纯数学，无图，难度未校准。")
        return investigate(text, 3 if height is None else height, seed)
    if topic == "auto" and form != "B":
        raise ValueError("自动组合当前仅开放综合题。")
    if payload["context"] and (
        form != "B" and topic not in CONTEXT or form == "A" and topic == "optimisation"
    ):
        raise ValueError("该模型未提供现实情景，请取消情景要求或更换模型。")
    matched = []
    if text:
        if topic != "auto" and (TOPICS[topic] in text or topic in text):
            matched.append(topic)
        for pattern, value in [
            (r"(\d+)\s*(?:个?小问|parts?)", parts),
            (r"(\d+)\s*(?:分|marks?)", marks),
        ]:
            for match in re.finditer(pattern, text):
                if int(match[1]) != value:
                    raise ValueError("文字中的分值或小问数与设置冲突。")
                matched.append(match[0])
        if re.search(r"图像|graph|图表", text):
            if bool(re.search("不要图|无图|no graph", text)) == figure:
                raise ValueError("文字与图像设置冲突。")
            matched.append("图像设置")
        if re.search("积分|integral", text):
            if topic not in ("auto", "piecewise", "density", "motion"):
                raise ValueError("当前路线不支持积分。")
            matched.append("积分")
        for regex, f in [
            (r"section\s*a", "A"),
            (r"section\s*b", "B"),
            (r"exam\s*1", "E1"),
        ]:
            if re.search(regex, text) and f != form:
                raise ValueError("卷式要求冲突。")
    goal = next(
        (
            k
            for k, r in [
                ("reserve", "储备|reserve"),
                ("capacity", "容量|capacity"),
                ("excess", "溢出|spill"),
            ]
            if re.search(r, text)
        ),
        None,
    )
    if (
        sum(
            bool(re.search(p, text))
            for p in ("储备|reserve", "容量|capacity", "溢出|spill")
        )
        > 1
    ):
        raise ValueError("多个后续目标尚无法联合验证。")
    topic, operations = resolve(form, topic, text, goal, seed)
    check_brief(text, form, topic, figure)
    matched.extend(operations)
    if operations or goal or TOPICS[topic] in text:
        matched.append(topic)
    if goal:
        if topic != "piecewise":
            raise ValueError("储备、容量及溢出决策仅用于分段流量模型。")
        matched.append(goal)
    if text and not matched:
        raise ValueError("未识别命题约束。请使用界面列出的主题或目标。")
    difficulty = payload["difficulty"]
    if (
        difficulty == "low"
        and form != "A"
        or difficulty == "high"
        and form != "B"
        or difficulty == "middle"
        and form != "E1"
    ):
        raise ValueError(
            "当前研究样例仅覆盖基础选择、中阶短答和高阶建模。可选自动估计。"
        )
    q = plan(form, topic, parts, marks, figure, seed, parameter=height, goal=goal)
    result = {
        "matched": list(dict.fromkeys([topic, *matched])),
        "level": {"A": "单步判别", "E1": "复合与迁移", "B": "更新模型与决策"}[form],
    }
    pages = issue(q)
    if not visible_budget(
        pages[0], {"form": form, "parts": parts, "marks": marks, "figure": figure}
    ):
        raise ValueError("印刷稿与要求不符。")
    return preview(result, pages)


def preview(result, pages):
    for label, data in zip(("student", "teacher"), pages, strict=True):
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if len(doc) > 1:
                result[label + "Pages"] = [
                    base64.b64encode(
                        doc[i]
                        .get_pixmap(matrix=pymupdf.Matrix(1.4, 1.4))
                        .tobytes("png")
                    ).decode("ascii")
                    for i in range(1, len(doc))
                ]
            image = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.55, 1.55)).tobytes("png")
        result[label] = [base64.b64encode(s).decode("ascii") for s in (image, data)]
    return result


def probe(payload):
    counts, k, replace = (payload[x] for x in ("counts", "k", "replace"))
    answer = payload["answer"].strip()
    if not re.fullmatch(r"\d{1,5}(?:/[1-9]\d{0,4})?", answer):
        raise ValueError("请输入整数或精确分数。")
    working = []
    for token in payload["steps"].split():
        if not re.fullmatch(r"[+-][123]{2,3}", token):
            raise ValueError("只接受带正负号的标签序列，用空格分隔。")
        working.append((token[1:], token[0] == "+"))
    r = trace_space.infer(counts, k, replace, answer, working)
    if not r["candidates"]:
        return {"message": "记录彼此冲突或超出当前计数模型。请核对算式，无法据此诊断。"}
    msg = f"相容的计数方式有 {r['candidates']:,} 种。"
    if "ask" in r:
        msg += f"建议追问是否计入了顺序 {r['ask']}。未计入和计入分别剩 {r['split'][0]:,} 和 {r['split'][1]:,} 种。"
    if r["unobservable"]:
        msg += f"另有 {len(r['unobservable'])} 种顺序不可能发生。"
    return {
        "message": msg
        + " 仅限可发生的顺序，每种顺序按全计或不计处理。无法判断真实理解程度。"
    }


class Studio(BaseHTTPRequestHandler):
    def reply(self, status, kind, data):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if (
            self.path not in ("/", "/methods")
            or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
        ):
            return self.send_error(404)
        if self.path == "/methods":
            return self.reply(200, "text/html; charset=utf-8", Path(__file__).with_name("methods.html").read_bytes())
        page = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
        self.reply(
            200,
            "text/html; charset=utf-8",
            page.replace("/*CONFIG*/", json.dumps([FORMS, TOPICS])).encode(),
        )

    def do_POST(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.path not in ("/methods", "/author", "/probe", "/intent", "/critique", "/proof")
            or self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if not 0 < n < 4096:
                raise ValueError("请求过长。")
            payload = json.loads(self.rfile.read(n))
            if self.path == "/methods":
                try:
                    from publish_methods import preview_edition
                except ImportError as exc:
                    raise ValueError("请安装本地排版依赖。") from exc
                result = preview_edition(payload)
            elif self.path == "/proof":
                result = review_proof(**payload)
            elif self.path == "/intent":
                if set(payload) != {"brief", "seed"}:
                    raise ValueError("请仅输入教学目标和种子。")
                result = from_intent(**payload)
            else:
                result = {"/author": author, "/probe": probe, "/critique": critique}[
                    self.path
                ](payload)
        except (
            TypeError,
            ValueError,
            KeyError,
            ArithmeticError,
            AssertionError,
            IndexError,
            AttributeError,
        ) as e:
            return self.reply(
                422, "application/json", json.dumps({"error": str(e)}).encode()
            )
        self.reply(200, "application/json", json.dumps(result).encode())


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    port = parser.parse_args().port
    with HTTPServer(("127.0.0.1", port), Studio) as server:
        print(f"ATHENA   http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
