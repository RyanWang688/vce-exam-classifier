"""Regression for paddle_reader v4/v5 (protocol sections 11, 12): D1 HTML entities, D2 marks text, D3 page furniture,
D4 foreign script, D5 headers written as maths.
Run: D:/workshop/vce-paddle/.venv/Scripts/python.exe -I -X utf8 tools/absolute/test_reader_v4.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paddle_reader as R  # noqa: E402

SIZE = [1654, 2339]


def page(n, texts, top=80):
    # one block per line so every line has its own box, top to bottom (top=80 puts the first lines in the header margin)
    return {'page': n, 'size': SIZE, 'blocks': [{'kind': 'text', 'box': [150, top + 60 * i, 1500, top + 30 + 60 * i], 'text': t} for i, t in enumerate(texts)]}


def full(q):
    return q['text'] + '\n' + '\n'.join(p['text'] for p in q['sub_parts'])


def main():
    ok = True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond); print('PASS' if cond else 'FAIL', name)

    # D1, D4
    check('D1 &lt; decoded', R.guard(None, None, r'\(|x| &lt; 3\)', rerun=False) == r'\(|x| < 3\)')
    check('D1 plain & kept', R.guard(None, None, r'a & b', rerun=False) == 'a & b')
    check('D4 Hangul line marked whole', R.guard(None, None, '깊퉁퉁ꉁꉁ √x', rerun=False) == '[unreadable]')
    check('D4 fabricated Chinese sentence: no digit survives', R.guard(None, None, '1. 2017年1月1日，公司成立。', rerun=False) == '[unreadable]')
    check('D4 only the foreign line is marked', R.guard(None, None, 'Find x.\n图\nSolve y.', rerun=False) == 'Find x.\n[unreadable]\nSolve y.')
    check('D4 Greek and maths untouched', R.guard(None, None, 'α β π ≤ √ ∫', rerun=False) == 'α β π ≤ √ ∫')

    # D3: scanned header OCR differs on each page, sometimes split over two lines
    pages = [page(0, ['ABSOLUTE AB1', 'Trial examination', 'Question 1', r'\(2\) marks', 'Solve x + 1 = 3.']),
             page(1, [r'ABSOLUTE \(AB_{1}\) Trial examination', 'Question 2', '1 mark', 'Find y.']),
             page(2, [r'ABSOLUTE \(AB1\)', 'Trial examination', 'Question 2 (continued)', 'Hence find z.'])]
    qs = R.assemble(pages)
    check('D3 two questions found', [q['question_number'] for q in qs] == [1, 2])
    check('D3 header removed everywhere', all('ABSOLUTE' not in full(q) and 'Trial' not in full(q) for q in qs))
    check('D3 question text kept', 'Solve x + 1 = 3.' in qs[0]['text'] and 'Hence find z.' in qs[1]['text'])
    # D2
    check('D2 \\(2\\) marks read as marks', qs[0]['marks'] == 2 and 'marks' not in qs[0]['text'])

    # D3 must never take marks or question lines as furniture, even when they repeat at the top of every page
    pages = [page(i, [f'Question {i + 1}', '2 marks', f'Text of question {i + 1}.'], top=300) for i in range(4)]
    qs = R.assemble(pages)
    check('D3 repeated "2 marks" kept as marks', [q['marks'] for q in qs] == [2, 2, 2, 2])
    check('D3 "Question 1" not confused with "Question 10"', [q['question_number'] for q in qs] == [1, 2, 3, 4])
    # the old margin rule must not remove a marks line that happens to sit in the header margin either
    pages = [page(i, [f'Question {i + 1}', '2 marks', f'Text of question {i + 1}.']) for i in range(4)]
    check('old margin rule keeps marks lines', [q['marks'] for q in R.assemble(pages)] == [2, 2, 2, 2])

    # D2 trailing marks at the end of a row
    pages = [page(0, ['Question 1', 'a. Find p.', 'Find the rate.    2 marks', 'b. Find q.    3 marks'])]
    q = R.assemble(pages)[0]
    check('D2 trailing row marks go to the part', [p['marks'] for p in q['sub_parts']] == [2, 3])
    check('D2 trailing marks removed from text', 'marks' not in full(q))

    # D5 headers written as maths (seed 13: the chain broke at Question 7)
    pages = [page(0, ['Question 1', '1 mark', 'Find a.', r'\(\mathbf{Question 2}\) 1 mark', 'Find b.', r'\(\text{Question 3}\)', '2 marks', 'Find c.'], top=300)]
    qs = R.assemble(pages)
    check('D5 chain continues through wrapped headers', [q['question_number'] for q in qs] == [1, 2, 3])
    check('D5 marks after a wrapped header', [q['marks'] for q in qs] == [1, 1, 2])
    check('D5 ordinary formula untouched', R.unwrap_header(r'\(\text{Differentiate } \sqrt{x}\)') == r'\(\text{Differentiate } \sqrt{x}\)')
    check('D5 bold vector untouched', R.unwrap_header(r'\(\mathbf{v}\) = 3i') == r'\(\mathbf{v}\) = 3i')
    check('D5 wrapped part label', R.unwrap_header(r'\(\mathbf{a.}\) Find p') == 'a. Find p')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
