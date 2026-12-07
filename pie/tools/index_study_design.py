"""Create a public locator index from a local, unmodified official Study Design."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from re import fullmatch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
EXPECTED = "ec2c932bf1f302cbc1a8c1da630a685b7520aa0c8e213cc3e99d11b2a0b27f84"


def study_index(path):
    digest = sha256(path.read_bytes()).hexdigest()
    if digest != EXPECTED:
        raise ValueError(f"Study Design revision differs from frozen digest: {digest}")
    with ZipFile(path) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(W + "body")
    groups = {}
    unit = group = outcome = None
    for index, node in enumerate(body):
        if node.tag != W + "p":
            continue
        style_node = node.find(f"{W}pPr/{W}pStyle")
        style = style_node.get(W + "val") if style_node is not None else ""
        content = "".join(n.text or "" for n in node.iter() if n.tag in (W + "t", M + "t")).strip()
        if style == "VCAAHeading1":
            scope = fullmatch(r"(Unit [12]|Units 3 and 4): Mathematical Methods", content)
            unit = {"Unit 1": "U1", "Unit 2": "U2", "Units 3 and 4": "U34"}[scope[1]] if scope else None
            group = outcome = None
        if unit is None:
            continue
        if style == "VCAAHeading2":
            area = fullmatch(r"Area of Study ([1-4])", content)
            group = f"{unit}.{('F', 'A', 'C', 'P')[int(area[1]) - 1]}" if area else None
            outcome = None
        if style == "VCAAHeading3" and (match := fullmatch(r"Outcome ([1-3])", content)):
            outcome = f"{unit}.O{match[1]}"
            group = outcome
        if outcome and style == "VCAAHeading5":
            group = f"{outcome}.{ {'Key knowledge': 'K', 'Key skills': 'S'}[content] }"
        include = (
            style.lower().startswith("vcaabullet")
            or group == outcome and style == "VCAAbody" and content.startswith("On completion")
        )
        if group and include and content:
            groups.setdefault(group, []).append((index, 2 if style.endswith("level2") else 1))
    return {
        "version": "vcaa-2023-2027",
        "source": "https://www.vcaa.vic.edu.au/sites/default/files/2025-10/2023MathematicsSD.docx",
        "sha256": digest,
        "locator": "Zero-based child index in word/document.xml body, then official bullet nesting level",
        "groups": groups,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path)
    args = parser.parse_args()
    print(json.dumps(study_index(args.docx), separators=(",", ":")))
