"""Run one third-party candidate over an OMNIVISION document list (charter section 4), fully offline.

Usage (inside the candidate's own venv):
  python -X utf8 run_candidate.py --cand paddle|mineru|docling|pix2text --split <split.json> --files <dir>
                                  --docxpdf <dir> --out <dir>

Every document is read from the sha-verified working copy and checked against its SHA-256 again. Each candidate gets
its designed input: page images rendered at 200 dpi for the image readers (paddle, pix2text), the original file for
MinerU and Docling (they parse PDF and Office natively). Word files go to the image readers as the Word-rendered PDF.
Paddle gets the PDF as a temporary file (cross-page batching). Output: <out>/<sha12>.json = {sha, cand, ok, error, pages: [{page, text}], text, sec, peak_gpu_mb}. Existing outputs
are kept (resume); a failure is recorded, never dropped.
"""
import os, sys, json, time, hashlib, argparse, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import netguard  # noqa: E402  must precede any third-party import

DPI = 200


def render(pdf_bytes):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_bytes)
    return [doc[i].render(scale=DPI / 72).to_pil().convert('RGB') for i in range(len(doc))]


class Paddle:
    def __init__(self):
        from paddleocr import PaddleOCRVL
        self.p = PaddleOCRVL()

    def run(self, data, kind, pdf):
        # whole PDF in one call: the pipeline batches regions across pages (44 s/page against 95 s/page page by page)
        import tempfile
        with tempfile.TemporaryDirectory(dir='D:/workshop/vce-omni/tmp') as td:
            f = os.path.join(td, 'doc.pdf')
            open(f, 'wb').write(pdf)
            out = []
            self.last_mid = []
            for i, r in enumerate(self.p.predict(f)):
                j = r.json
                j = j.get('res', j) if isinstance(j, dict) else {}
                self.last_mid.append({'page': i, 'width': j.get('width'), 'height': j.get('height'),
                                      'blocks': j.get('parsing_res_list', [])})
                md = r.markdown
                out.append({'page': i, 'text': md.get('markdown_texts', '') if isinstance(md, dict) else str(md)})
        return out

    def peak(self):
        import paddle
        return paddle.device.cuda.max_memory_allocated() // 2 ** 20


class MinerU:
    def __init__(self):
        from mineru.backend.analyze import doc_analyze
        self.f = doc_analyze

    def run(self, data, kind, pdf):
        mid, _ = self.f(data, effort='high', file_suffix='docx' if kind == 'docx' else 'pdf')
        from mineru.render.markdown import render_markdown
        self.last_mid = mid  # saved beside the output with --save-mid (block/span boxes for OMNIVISION; protected text)
        return [{'page': None, 'text': render_markdown(mid)}]

    def peak(self):
        return None


class Docling:
    def __init__(self):
        from docling.document_converter import DocumentConverter, PdfFormatOption, WordFormatOption
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        o = PdfPipelineOptions(artifacts_path='D:/workshop/vce-omni/weights/docling')
        o.do_formula_enrichment = True
        o.do_ocr = True
        self.c = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=o)})

    def run(self, data, kind, pdf):
        import io
        from docling.datamodel.base_models import DocumentStream
        r = self.c.convert(DocumentStream(name='doc.' + ('docx' if kind == 'docx' else 'pdf'), stream=io.BytesIO(data)))
        d = r.document
        n = len(d.pages) if getattr(d, 'pages', None) else 0
        if kind != 'docx' and n:
            return [{'page': p - 1, 'text': d.export_to_markdown(page_no=p)} for p in sorted(d.pages)]
        return [{'page': None, 'text': d.export_to_markdown()}]

    def peak(self):
        import torch
        return torch.cuda.max_memory_allocated() // 2 ** 20


class Pix2Text:
    def __init__(self):
        from pix2text import Pix2Text as P
        import onnxruntime as ort
        dev = 'cuda' if 'CUDAExecutionProvider' in ort.get_available_providers() else 'cpu'
        self.dev = dev
        self.p = P.from_config(enable_formula=True, enable_table=True, device=dev)

    def run(self, data, kind, pdf):
        import tempfile
        out = []
        for i, im in enumerate(render(pdf)):
            with tempfile.TemporaryDirectory(dir='D:/workshop/vce-omni/tmp') as td:
                out.append({'page': i, 'text': str(self.p.recognize_page(im, page_id=str(i)).to_markdown(td))})
        return out

    def peak(self):
        return None


CANDS = {'paddle': Paddle, 'mineru': MinerU, 'docling': Docling, 'pix2text': Pix2Text}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cand', required=True, choices=CANDS)
    ap.add_argument('--split', required=True)
    ap.add_argument('--files', required=True)
    ap.add_argument('--docxpdf', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--save-mid', action='store_true', help='MinerU: also write <sha12>.mid.json')
    ap.add_argument('--only', help='comma-separated sha12 list')
    a = ap.parse_args()
    assert netguard.selftest(), 'network guard not active'
    os.makedirs(a.out, exist_ok=True)
    os.makedirs('D:/workshop/vce-omni/tmp', exist_ok=True)
    t0 = time.time()
    eng = CANDS[a.cand]()
    print('init', a.cand, round(time.time() - t0, 1), flush=True)
    for p in json.load(open(a.split, encoding='utf8'))['papers']:
        sha = p['sha']
        if a.only and sha[:12] not in a.only.split(','):
            continue
        dst = os.path.join(a.out, sha[:12] + '.json')
        if os.path.exists(dst):
            continue
        data = open(os.path.join(a.files, p['rel']), 'rb').read()
        assert hashlib.sha256(data).hexdigest() == sha, 'sha mismatch ' + sha[:12]
        kind = 'docx' if p['rel'].endswith('.docx') else 'pdf'
        pdf = open(os.path.join(a.docxpdf, sha[:12] + '.pdf'), 'rb').read() if kind == 'docx' else data
        rec = {'sha': sha, 'cand': a.cand, 'kind': kind, 'ok': False, 'error': None, 'pages': [], 'text': ''}
        t = time.time()
        try:
            rec['pages'] = eng.run(data, kind, pdf)
            rec['text'] = '\n\n'.join(x['text'] or '' for x in rec['pages'])
            rec['ok'] = True
        except Exception as e:  # recorded as a failure, stays in the denominator
            rec['error'] = '%s: %s' % (type(e).__name__, str(e)[:300])
            traceback.print_exc()
        rec['sec'] = round(time.time() - t, 1)
        try:
            rec['peak_gpu_mb'] = eng.peak()
        except Exception:
            rec['peak_gpu_mb'] = None
        rec['blocked'] = list(netguard.BLOCKED)
        json.dump(rec, open(dst, 'w', encoding='utf8'), ensure_ascii=False)
        if a.save_mid and getattr(eng, 'last_mid', None) is not None:
            m = eng.last_mid; m = m.model_dump(mode='json') if hasattr(m, 'model_dump') else m
            json.dump(m, open(os.path.join(a.out, sha[:12] + '.mid.json'), 'w', encoding='utf8'), ensure_ascii=False, default=str)
            eng.last_mid = None
        print(sha[:12], kind, 'ok' if rec['ok'] else 'FAIL', rec['sec'], 's', len(rec['text']), 'chars', flush=True)
    print('done', a.cand, round(time.time() - t0, 1), 'blocked', netguard.BLOCKED, flush=True)


if __name__ == '__main__':
    main()
