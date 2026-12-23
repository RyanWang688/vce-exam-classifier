"""Rebuild the OMNIVISION scan recogniser (environments + model weights) after the local copy was deleted.

  uv run --python 3.12 python tools/omnivision/restore/restore.py [--root D:/workshop] [--check]

Installs six pinned Python environments (*.lock) and downloads every model file listed in models.json from its public
source at a fixed revision. Every file must match its recorded size and SHA-256, otherwise it is deleted and the run
fails. Safe to re-run: finished parts are skipped. --check only verifies, downloads nothing. No protected exam
material is involved. Needs uv, about 32 GB of disk plus a package cache of about 11 GB (delete it afterwards).
"""
import argparse, concurrent.futures as cf, hashlib, json, os, shutil, subprocess, sys, time, urllib.request, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = '3.12.16'
CUDA_TORCH = 'https://download.pytorch.org/whl/cu128'
CUDA_PADDLE = 'https://www.paddlepaddle.org.cn/packages/stable/cu126/'
ENVS = {  # lock file -> (environment directory, extra package index, import that proves it works)
    'paddle': ('vce-omni/envs/paddle', CUDA_PADDLE, 'import paddle; from paddleocr import PaddleOCRVL; assert paddle.device.is_compiled_with_cuda()'),
    'unimernet': ('vce-omni/envs/unimernet', CUDA_TORCH, 'import torch; from unimernet.models.unimernet.unimernet import UniMERModel; assert torch.version.cuda'),
    'mineru': ('vce-omni/envs/mineru', CUDA_TORCH, 'from mineru.backend.analyze import doc_analyze'),
    'docling': ('vce-omni/envs/docling', CUDA_TORCH, 'from docling.document_converter import DocumentConverter'),
    'pix2text': ('vce-omni/envs/pix2text', CUDA_TORCH, 'import pypdfium2; from pix2text import Pix2Text'),
    'absolute-paddle': ('vce-paddle/.venv', CUDA_TORCH, 'import torch, transformers, pypdfium2; assert torch.version.cuda'),
}


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 22), b''):
            h.update(b)
    return h.hexdigest()


def good(path, m):
    return os.path.exists(path) and os.path.getsize(path) == m['size'] and sha(path) == m['sha256']


def fetch(root, m):
    dst = os.path.join(root, m['path'])
    if good(dst, m):
        return 'kept'
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    part = dst + '.part'
    if 'text' in m:
        open(part, 'wb').write(m['text'].encode())
    else:
        for i in range(4):
            try:
                req = urllib.request.Request(m['url'], headers={'User-Agent': 'python'})
                with urllib.request.urlopen(req, timeout=60) as r, open(part, 'wb') as f:
                    shutil.copyfileobj(r, f, 1 << 22)
                break
            except OSError:
                if i == 3:
                    raise
                time.sleep(5 * (i + 1))
        if 'zip' in m:
            with zipfile.ZipFile(part) as z:
                data = z.read(next(n for n in z.namelist() if n.endswith('/' + m['zip']) or n == m['zip']))
            open(part, 'wb').write(data)
    if not good(part, m):
        os.remove(part)
        raise RuntimeError('SHA-256 mismatch: ' + m['path'])
    os.replace(part, dst)
    return 'fetched'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--root', default='D:/workshop')
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    bad = []
    models = [m for m in json.load(open(os.path.join(HERE, 'models.json'), encoding='utf8')) if not m.get('derived')]
    if a.check:
        bad += [m['path'] for m in models if not good(os.path.join(root, m['path']), m)]
    else:
        with cf.ThreadPoolExecutor(4) as ex:
            jobs = {ex.submit(fetch, root, m): m for m in models}
            for j in cf.as_completed(jobs):
                try:
                    r = j.result()
                    if jobs[j]['size'] > 5e7:
                        print(r, jobs[j]['path'], flush=True)
                except Exception as e:
                    bad.append('%s: %s' % (jobs[j]['path'], e))
    print('models', len(models) - len(bad), '/', len(models), flush=True)
    env = dict(os.environ, UV_LINK_MODE='copy', PYTHONUTF8='1')
    env.setdefault('UV_CACHE_DIR', os.path.join(root, 'vce-omni', 'uv-cache'))
    for name, (rel, index, probe) in ENVS.items():
        d = os.path.join(root, rel); py = os.path.join(d, 'Scripts', 'python.exe'); lock = os.path.join(HERE, name + '.lock')
        if not a.check:
            if not os.path.exists(py):
                subprocess.run(['uv', 'venv', '-q', '--python', PYTHON, d], check=True, env=env)
            # --no-deps: the lock is the complete list; two packages declare ranges the working set deliberately overrides
            r = subprocess.run(['uv', 'pip', 'install', '-q', '--no-deps', '--index-strategy', 'unsafe-best-match',
                                '--extra-index-url', index, '--python', py, '-r', lock], env=env)
            if r.returncode:
                bad.append(name + ': install failed'); continue
        got = subprocess.run(['uv', 'pip', 'freeze', '--python', py], env=env, capture_output=True, text=True).stdout.split()
        want = open(lock, encoding='utf8').read().split()
        penv = dict(env, **weights_env(root))
        ok = set(got) == set(want) and subprocess.run([py, '-W', 'ignore', '-c', probe], env=penv, capture_output=True).returncode == 0
        print('env', name, len(want), 'packages', 'ok' if ok else 'BAD', flush=True)
        if not ok:
            bad.append(name + ': packages or import check')
    for d in ('vce-omni/tmp', 'vce-paddle/cache'):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    print('\n'.join(['FAILED'] + bad) if bad else 'ALL OK')
    sys.exit(bool(bad))


def weights_env(root):
    w = os.path.join(root, 'vce-omni', 'weights').replace('\\', '/')
    return {'HF_HOME': w + '/hf', 'PADDLE_PDX_CACHE_HOME': w + '/paddlex', 'MINERU_HOME': w + '/mineru',
            'XDG_CACHE_HOME': w + '/mineru-cache', 'CNOCR_HOME': w + '/cnocr', 'CNSTD_HOME': w + '/cnstd',
            'PIX2TEXT_HOME': w + '/pix2text', 'PYTHONIOENCODING': 'utf8', 'USE_HUB_KERNELS': 'NO'}


if __name__ == '__main__':
    main()
