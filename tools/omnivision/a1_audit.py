"""Charter A1 section 8.4 audit sample: fixed seed, then render each sampled question region for visual review.

Writes <out>/sample.json and <out>/<n>-<sha12>-<key>.png (protected page images: local evidence only, never commit).
"""
import argparse, json, os, random, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: F401,E402
import truth_v2 as T  # noqa: E402

SEED = 'a1-2026-12-18'  # --seed overrides (A2/A3 audits)


def regions(data):
    """same region rule as truth_v2.native: list of (key, [(page, y_top_px_from_top, y_bottom)])"""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    pages, all_lines = [], []
    for pi in range(len(doc)):
        chars = T.page_chars(doc[pi]); lines = T.page_lines(chars)
        pages.append(doc[pi].get_height())
        for text, top, _ in lines:
            all_lines.append((pi, text.strip(), top))
    keys = T.key_sequence([x[1] for x in all_lines])
    out = {}
    for n, (key, i) in enumerate(keys):
        p0, _, t0 = all_lines[i]
        p1, t1 = (all_lines[keys[n + 1][1]][0], all_lines[keys[n + 1][1]][2]) if n + 1 < len(keys) else (len(pages) - 1, None)
        segs = []
        for pi in range(p0, p1 + 1):
            a = pages[pi] - t0 if pi == p0 else 0
            b = pages[pi] - t1 if (pi == p1 and t1 is not None) else pages[pi]
            if b > a:
                segs.append((pi, a, b))
        out[key] = segs
    return doc, out


def render(doc, segs, path, dpi=110):
    from PIL import Image
    s = dpi / 72
    ims = []
    for pi, a, b in segs:
        im = doc[pi].render(scale=s, grayscale=True).to_pil()
        ims.append(im.crop((0, max(0, int(a * s) - 4), im.width, min(im.height, int(b * s) + 4))))
    W = max(i.width for i in ims); H = sum(i.height for i in ims) + 6 * (len(ims) - 1)
    out = Image.new('L', (W, H), 255); y = 0
    for i in ims:
        out.paste(i, (0, y)); y += i.height + 6
    out.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--elig', required=True); ap.add_argument('--truth', required=True)
    ap.add_argument('--files', required=True); ap.add_argument('--docxpdf', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--seed', default=SEED)
    ap.add_argument('--fq', default='', help='F accepted low-recall questions sha12:qnum,... (8.4)')
    a = ap.parse_args()
    EL = json.load(open(a.elig, encoding='utf8'))['docs']; TR = json.load(open(a.truth, encoding='utf8'))
    pool = {'native_eligible': [], 'native_ineligible': [], 'docx_eligible': []}
    for sha in sorted(EL):
        d = EL[sha]
        for k in sorted(d['questions']):
            q = d['questions'][k]
            if len(q['alnum_ms'] if 'alnum_ms' in q else TR[sha]['question_alnum'].get(k, '')) < 20:
                continue
            e = d['questions'][k]['eligible']
            if d['kind'] == 'native':
                pool['native_eligible' if e else 'native_ineligible'].append((sha, k))
            elif e:
                pool['docx_eligible'].append((sha, k))
    rng = random.Random(a.seed)
    sample = {'native_eligible': rng.sample(pool['native_eligible'], min(20, len(pool['native_eligible']))),
              'native_ineligible': rng.sample(pool['native_ineligible'], min(10, len(pool['native_ineligible']))),
              'docx_eligible': rng.sample(pool['docx_eligible'], min(10, len(pool['docx_eligible'])))}
    full = {s[:12]: s for s in TR}
    fq = []
    for item in filter(None, a.fq.split(',')):
        s12, q = item.split(':'); sha = full[s12]
        k = [k for k in TR[sha]['question_alnum'] if k.endswith(':' + q)][0]
        fq.append((sha, k))
    sample['f_accepted_low_recall'] = fq
    os.makedirs(a.out, exist_ok=True)
    rows, n = [], 0
    for group, items in sample.items():
        for sha, k in items:
            n += 1
            kind = EL[sha]['kind'] if sha in EL else 'native'
            row = {'n': n, 'group': group, 'sha': sha, 'key': k, 'kind': kind, 'truth_alnum': TR[sha]['question_alnum'].get(k, ''), 'audit_text': (EL.get(sha, {}).get('questions', {}).get(k) or {}).get('audit_text'),
                   'eligibility': EL.get(sha, {}).get('questions', {}).get(k)}
            ext = '.docx' if kind == 'docx' else '.pdf'
            src = os.path.join(a.files, sha + ext)
            pdfsrc = src if kind != 'docx' else os.path.join(a.docxpdf, sha[:12] + '.pdf')  # Word-rendered copy, for viewing only
            if pdfsrc:
                doc, reg = regions(open(pdfsrc, 'rb').read())
                if k in reg:
                    row['image'] = '%02d-%s-%s.png' % (n, sha[:12], k.replace(':', '_'))
                    render(doc, reg[k], os.path.join(a.out, row['image']))
            rows.append(row)
    json.dump({'seed': a.seed, 'pool_sizes': {g: len(v) for g, v in pool.items()}, 'rows': rows},
              open(os.path.join(a.out, 'sample.json'), 'w', encoding='utf8'), indent=1, ensure_ascii=False)
    print({g: len(v) for g, v in pool.items()}, 'sampled', len(rows))


if __name__ == '__main__':
    main()
