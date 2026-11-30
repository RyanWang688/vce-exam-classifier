"""Print the structure lines of an original paper to help a person annotate ground truth.

Uses pdfplumber / python-docx (independent of the app's own parser) and prints only lines that look like
question headings, section headings, sub-part labels and marks, with page numbers, so the annotator can
read the structure quickly and open the original where it is unclear. Prints to the console only; do not
save the output into the repository (it contains fragments of exam text).
Usage: python -I gt_dump.py <file> [--all]
"""
import re, sys

sys.stdout.reconfigure(encoding="utf-8")
path = sys.argv[1]
show_all = "--all" in sys.argv
STRUCT = re.compile(r"^(question\s*\d+|section\s*[a-z0-9]|part\s+[a-z]\b|\(?[a-l][.)]\s|\(?(?:i|ii|iii|iv|v|vi)[.)]\s|total|end of|.*\bmarks?\b\.?\s*\)?$|.*\[\d+\]\s*$)", re.I)


def lines_pdf(p):
    import pdfplumber
    with pdfplumber.open(p) as pdf:
        for n, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            for line in text.split("\n"):
                yield n, line.strip()


def lines_docx(p):
    import docx
    d = docx.Document(p)
    for para in d.paragraphs:
        yield 0, para.text.strip()
    for t in d.tables:
        for row in t.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    yield 0, para.text.strip()


gen = lines_docx(path) if path.lower().endswith(".docx") else lines_pdf(path)
out = []
last = None
for page, line in gen:
    if not line or line == last:
        continue
    last = line
    if re.match(r"[A-E][.)]\s", line) and not show_all:
        continue  # multiple-choice options
    if show_all or STRUCT.match(line):
        out.append((page, line))
    if not show_all and re.match(r"end of (?:examination|question and answer book|paper|exam)", line, re.I):
        break  # solutions bound after the paper are not part of it
# runs of bare "Question N" lines (multiple choice) are printed as one range
i = 0
while i < len(out):
    page, line = out[i]
    bare = re.fullmatch(r"question\s*(\d+)", line, re.I)
    j = i
    while bare and j + 1 < len(out) and re.fullmatch(r"question\s*(\d+)", out[j + 1][1], re.I):
        j += 1
    if bare and j > i:
        print(f"p{page}-{out[j][0]}: Questions {bare.group(1)}..{re.search(r'\d+', out[j][1]).group()} (bare, {j - i + 1} lines)")
        i = j + 1
        continue
    print(f"p{page}: {line if len(line) <= 70 else line[:40] + ' … ' + line[-25:]}")
    i += 1
