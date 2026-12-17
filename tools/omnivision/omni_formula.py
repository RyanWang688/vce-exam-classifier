"""OMNIVISION v1 [M]: independent formula reading with UniMERNet-small for every display-formula block of reader A
(MinerU) and reader B (PaddleOCR-VL). Runs in the unimernet venv, offline. Output <out>/<sha12>.formulas.json =
{"A|page|x0,y0,x1,y1": [latex], ...}. UniMERNet shares neither architecture nor training corpus with A or B's
recognisers (charter section 2), so its agreement is independent evidence for a formula.
"""
import argparse, json, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: E402

W = 'D:/workshop/vce-omni/weights/unimernet_small'
DPI = 200


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', required=True)
    ap.add_argument('--files', required=True)
    ap.add_argument('--mid', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    assert netguard.selftest(), 'network guard not active'
    import torch, pypdfium2 as pdfium
    from omegaconf import OmegaConf
    from unimernet.models.unimernet.unimernet import UniMERModel
    from unimernet.processors.formula_processor import FormulaImageEvalProcessor
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from omni_fuse import blocks_a, blocks_b
    cfg = OmegaConf.create({'model_name': W, 'model_config': {'model_name': W, 'max_seq_len': 384}, 'tokenizer_name': 'nougat',
                            'tokenizer_config': {'path': W}, 'load_finetuned': False, 'load_pretrained': False})
    model = UniMERModel.from_config(cfg)
    msg = model.load_checkpoint(W + '/unimernet_small.pth')
    assert not msg.missing_keys, 'missing keys'
    model = model.to('cuda').eval()
    vis = FormulaImageEvalProcessor(image_size=[192, 672])
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time(); n = 0
    for p in json.load(open(a.split, encoding='utf8'))['papers']:
        s = p['sha'][:12]
        dst = os.path.join(a.out, s + '.formulas.json')
        if os.path.exists(dst):
            continue
        fa = os.path.join(a.mid, 'mineru', s + '.mid.json'); fb = os.path.join(a.mid, 'paddle', s + '.mid.json')
        if not (os.path.exists(fa) and os.path.exists(fb)):
            print(s, 'missing reader output', flush=True); continue
        eqs = []
        for r, pages in (('A', blocks_a(json.load(open(fa, encoding='utf8')))), ('B', blocks_b(json.load(open(fb, encoding='utf8'))))):
            for bl in pages:
                eqs += [(r, b) for b in bl if b['kind'] == 'eq']
        doc = pdfium.PdfDocument(open(os.path.join(a.files, p['rel']), 'rb').read())
        imgs, res = {}, {}
        for r, b in eqs:
            pg = b['page']
            if pg not in imgs:
                imgs[pg] = doc[pg].render(scale=DPI / 72).to_pil().convert('RGB')
            im = imgs[pg]; Wd, Hd = im.size
            x0, y0, x1, y1 = b['bbox']
            crop = im.crop((max(0, int(x0 * Wd) - 3), max(0, int(y0 * Hd) - 3), min(Wd, int(x1 * Wd) + 3), min(Hd, int(y1 * Hd) + 3)))
            if crop.size[0] < 4 or crop.size[1] < 4:
                continue
            with torch.no_grad():
                o = model.generate({'image': vis(crop).unsqueeze(0).to('cuda')})
            key = '%s|%d|%s' % (r, pg, ','.join('%.4f' % v for v in b['bbox']))
            res.setdefault(key, []).append(o['pred_str'][0] if isinstance(o, dict) else str(o))
            n += 1
        json.dump(res, open(dst, 'w', encoding='utf8'), ensure_ascii=False)
        print(s, len(eqs), 'formulas', flush=True)
    print('done', n, 'crops', round(time.time() - t0, 1), 's peak MB', torch.cuda.max_memory_allocated() // 2 ** 20,
          'blocked', netguard.BLOCKED, flush=True)


if __name__ == '__main__':
    main()
