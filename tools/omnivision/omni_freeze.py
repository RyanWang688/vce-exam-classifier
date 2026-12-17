"""OMNIVISION freeze manifest (charter section 16): sha256 of the candidate code, its thresholds, and every weight file
the readers load. Output is a text manifest; the summary goes into the charter before any val run.

  python -X utf8 omni_freeze.py --weights D:/workshop/vce-omni/weights --out <manifest.txt>
"""
import argparse, hashlib, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = ['omni_fuse.py', 'omni_formula.py', 'omni_local.py', 'omni_verdict.py', 'run_candidate.py', 'netguard.py',
        'rv1_truth.py', 'score_t1.py', 't2dev_score.py', 'bank_to_out.py']
WEIGHT_DIRS = ['mineru', 'hf', 'paddlex/official_models', 'unimernet_small', 'pix2text', 'cnocr', 'cnstd']
SKIP_EXT = ('.lock', '.log', '.pyc', '.tmp')


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 22), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--weights', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    sys.path.insert(0, HERE)
    import omni_fuse
    lines = ['# OMNIVISION freeze manifest', '# version ' + omni_fuse.VERSION, '# thresholds ' + json.dumps(omni_fuse.P, sort_keys=True), '## code']
    for c in CODE:
        lines.append('%s  tools/omnivision/%s' % (sha(os.path.join(HERE, c)), c))
    for d in WEIGHT_DIRS:
        root = os.path.join(a.weights, d)
        files = []
        for dp, dn, fn in os.walk(root):
            dn.sort()
            for f in sorted(fn):
                if f.endswith(SKIP_EXT):
                    continue
                p = os.path.join(dp, f)
                files.append((os.path.relpath(p, a.weights).replace('\\', '/'), sha(p), os.path.getsize(p)))
        agg = hashlib.sha256(''.join('%s %s\n' % (r, h) for r, h, _ in files).encode()).hexdigest()
        lines.append('## weights %s  files %d  bytes %d  aggregate %s' % (d, len(files), sum(s for *_, s in files), agg))
        lines += ['%s  %s' % (h, r) for r, h, _ in files]
    open(a.out, 'w', encoding='utf8', newline='\n').write('\n'.join(lines) + '\n')
    print('\n'.join(l for l in lines if l.startswith('#')))


if __name__ == '__main__':
    main()
