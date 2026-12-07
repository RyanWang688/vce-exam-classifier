"""Audit ORACLE II student-visible raster evidence and export original examples."""

import argparse
import hashlib
import json
import sys
import unittest
from pathlib import Path
from typing import ClassVar

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from vce_pie.oracle.corpus import DevCorpus
from vce_pie.oracle.readback import read_plane, read_table
from vce_pie.oracle.scene import PAPER, SHADING, UNITS, InsufficientFigure, Plane, face
from vce_pie.oracle.scene_examples import FOLLOW_UP, SLICE, draw, export, readable
from vce_pie.oracle.scene_similarity import screen_examples
from vce_pie.oracle.scene_tasks import TASKS, solve_student


def changed(raw, paint):
    from io import BytesIO

    from PIL import Image, ImageDraw

    image = Image.open(BytesIO(raw)).convert("RGB")
    replacement = paint(image, ImageDraw.Draw(image))
    out = BytesIO()
    (replacement if replacement is not None else image).save(out, format="PNG")
    return out.getvalue()


def damage_tick(_, brush):
    brush.rectangle((196, 303, 252, 329), fill=PAPER)
    brush.text((224, 306), "3", font=face(), fill=(22, 43, 61), anchor="mt")


def damage_unit(_, brush):
    brush.rectangle((84, 14, 245, 49), fill=PAPER)
    brush.text((84, 35), "KM", font=face(), fill=UNITS, anchor="lm")


def reverse_legend(_, brush):
    brush.rectangle((524, 20, 552, 45), fill=PAPER)
    brush.text((525, 24), "B", font=face(), fill=(22, 43, 61))


def erase_curve(_, brush):
    brush.rectangle((265, 68, 318, 281), fill=PAPER)


def erase_shading(image, _):
    px = image.load()
    for y in range(54, 295):
        for x in range(84, 645):
            if px[x, y] == SHADING:
                px[x, y] = PAPER


class RasterAudit(unittest.TestCase):
    records: ClassVar[dict] = {}

    def cases(self, examples):
        for example in examples:
            with self.subTest(example=example.code):
                task = TASKS[example.task]
                image, alternate = draw(example.scene), draw(example.alternate)
                self.assertEqual(image, draw(example.scene))
                self.assertNotEqual(image, alternate)
                reader = read_plane if isinstance(example.scene, Plane) else read_table
                self.assertEqual(reader(image), example.scene)
                self.assertEqual(reader(alternate), example.alternate)
                original = solve_student(task.question, image)
                counterfactual = solve_student(task.question, alternate)
                self.assertIs(type(original[-1].value), type(example.expected))
                self.assertEqual(original[-1].value, example.expected)
                self.assertEqual(counterfactual[-1].value, example.alternate_expected)
                # Both images satisfy the same printed text. Their distinct correct answers
                # form the witness that the text by itself does not identify an answer.
                self.assertNotEqual(original[-1].value, counterfactual[-1].value)
                with self.assertRaises(InsufficientFigure):
                    solve_student(task.question, b"")
                self.records[example.code] = {
                    "operation_path": task.graph.operations,
                    "answer": readable(original[-1].value),
                    "counterfactual_answer": readable(counterfactual[-1].value),
                    "student_image_sha256": hashlib.sha256(image).hexdigest(),
                    "counterfactual_image_sha256": hashlib.sha256(
                        alternate
                    ).hexdigest(),
                }

    def test_01_vertical_slice(self):
        self.cases(SLICE)

    def test_02_follow_up(self):
        self.cases(FOLLOW_UP)

    def test_03_visible_attacks(self):
        flow = SLICE[0]
        shade = SLICE[6]
        attacks = (
            ("wrong axis number", flow, damage_tick),
            ("incompatible axis unit", flow, damage_unit),
            ("moved or erased visible segments", flow, erase_curve),
            ("missing actual shade", shade, erase_shading),
            ("cropped frame", flow, lambda image, _: image.crop((0, 0, 540, 350))),
            ("wrong named series", flow, reverse_legend),
        )
        for name, case, attack in attacks:
            with self.subTest(attack=name), self.assertRaises(InsufficientFigure):
                solve_student(
                    TASKS[case.task].question, changed(draw(case.scene), attack)
                )
        with self.assertRaises(InsufficientFigure):
            solve_student(TASKS[flow.task].question, draw(SLICE[9].scene))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slice-only", action="store_true")
    parser.add_argument("--export", type=Path)
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--split", type=Path)
    parser.add_argument("--dev-bank", type=Path)
    args = parser.parse_args()
    if bool(args.split) != bool(args.dev_bank):
        parser.error("--split and --dev-bank must be provided together")
    names = ["test_01_vertical_slice", "test_03_visible_attacks"]
    if not args.slice_only:
        names.insert(1, "test_02_follow_up")
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.TestSuite(RasterAudit(n) for n in names)
    )
    if not result.wasSuccessful():
        return 1
    cases = SLICE if args.slice_only else (*SLICE, *FOLLOW_UP)
    if args.export:
        export(args.export, cases)
    if args.metrics:
        evidence = RasterAudit.records
        metrics = {
            "cases": evidence,
            "graph_count": sum(isinstance(e.scene, Plane) for e in cases),
            "table_count": sum(not isinstance(e.scene, Plane) for e in cases),
            "reasoning_path_count": len({TASKS[e.task].operations for e in cases}),
            "valid_counterfactual_pairs": len(evidence),
            "insufficient_or_mismatched_images_rejected": 7,
        }
        corpus = DevCorpus(args.split, args.dev_bank) if args.split else None
        metrics["originality"] = screen_examples(cases, corpus)
        args.metrics.write_text(
            json.dumps(metrics, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
