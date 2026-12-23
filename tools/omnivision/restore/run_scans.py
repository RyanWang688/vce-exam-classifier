"""Read a folder of scanned PDF papers with OMNIVISION v1 (same steps as the RV1-val run), offline.

  uv run --python 3.12 python tools/omnivision/restore/run_scans.py --pdfs <folder> --out <folder> [--root D:/workshop]

Output: <out>/bank/<sha12>.bank.json, one entry per question with status accept / quarantine. accept is NOT a
guarantee (RV1-val: 2 of 42 accepted questions were wrong), so check every question before importing it.
Papers and outputs are protected text: keep both folders outside any repository.
"""
import argparse, glob, hashlib, json, os, shutil, subprocess, sys

from restore import weights_env

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('--pdfs', required=True)
ap.add_argument('--out', required=True)
ap.add_argument('--root', default='D:/workshop')
a = ap.parse_args()
root = os.path.abspath(a.root).replace('\\', '/'); out = os.path.abspath(a.out).replace('\\', '/')
tools = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.makedirs(out + '/files', exist_ok=True)
papers = []
for f in sorted(glob.glob(os.path.join(a.pdfs, '*.pdf'))):
    s = hashlib.sha256(open(f, 'rb').read()).hexdigest()
    shutil.copyfile(f, f'{out}/files/{s}.pdf')
    papers.append({'rel': s + '.pdf', 'sha': s, 'name': os.path.basename(f)})
assert papers, 'no PDF in ' + a.pdfs
split = out + '/papers.json'
json.dump({'papers': papers}, open(split, 'w', encoding='utf8'), ensure_ascii=False, indent=1)
if root.lower() != 'd:/workshop':  # the frozen tools name D:/workshop; use a patched copy, never edit the frozen files
    code = out + '/code'; os.makedirs(code, exist_ok=True)
    for f in glob.glob(tools + '/*.py'):
        t = open(f, encoding='utf8').read().replace('D:/workshop/vce-omni', root + '/vce-omni')
        open(os.path.join(code, os.path.basename(f)), 'w', encoding='utf8', newline='\n').write(t)
    tools = code
env = dict(os.environ, **weights_env(root))


def step(venv, script, *args):
    print('==', script, *args[:2], flush=True)
    subprocess.run([f'{root}/vce-omni/envs/{venv}/Scripts/python.exe', '-X', 'utf8', '-W', 'ignore', script, *args], cwd=tools, env=env, check=True)


base = ['--split', split, '--files', out + '/files']
for c in ('mineru', 'paddle'):
    step(c, 'run_candidate.py', '--cand', c, *base, '--docxpdf', out, '--out', f'{out}/mid/{c}', '--save-mid')
fuse = [*base, '--mid', out + '/mid', '--formulas', out + '/mid/formulas']
step('unimernet', 'omni_formula.py', *base, '--mid', out + '/mid', '--out', out + '/mid/formulas')
step('docling', 'omni_fuse.py', *fuse, '--out', out + '/mid/pass1', '--bank', out + '/mid/pass1-bank', '--emit-jobs', out + '/mid/jobs')
step('pix2text', 'omni_local.py', *base, '--jobs', out + '/mid/jobs', '--out', out + '/mid/local')
step('docling', 'omni_fuse.py', *fuse, '--local', out + '/mid/local', '--out', out + '/result', '--bank', out + '/bank')
print('done:', out + '/bank')
