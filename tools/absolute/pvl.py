"""PaddleOCR-VL-1.8 local element-level runner (transformers native, no remote code)."""
import sys, json, time, torch
from transformers import AutoModelForImageTextToText, AutoProcessor
import os
W = os.environ.get('PADDLEOCR_VL_WEIGHTS', 'D:/workshop/vce-paddle/weights/PaddleOCR-VL-1.8')
PROMPTS = {'ocr': 'OCR:', 'table': 'Table Recognition:', 'formula': 'Formula Recognition:', 'chart': 'Chart Recognition:', 'spotting': 'Spotting:'}
_m = _p = None
def load():
    global _m, _p
    if _m is None:
        _m = AutoModelForImageTextToText.from_pretrained(W, dtype=torch.bfloat16, local_files_only=True).to('cuda').eval()
        _p = AutoProcessor.from_pretrained(W, local_files_only=True)
    return _m, _p
def run(img, task='ocr', max_new_tokens=2048):
    m, p = load()
    msgs = [{'role': 'user', 'content': [{'type': 'image', 'image': img}, {'type': 'text', 'text': PROMPTS[task]}]}]
    from PIL import Image
    if task == 'spotting' and img.width < 1500 and img.height < 1500:
        img = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
        msgs[0]['content'][0]['image'] = img
    max_pixels = (2048 if task == 'spotting' else 1280) * 28 * 28
    inputs = p.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors='pt',
        processor_kwargs={'images_kwargs': {'size': {'shortest_edge': p.image_processor.size['shortest_edge'], 'longest_edge': max_pixels}}}).to(m.device)
    t = time.time()
    with torch.inference_mode():
        out = m.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False, use_cache=True)
    text = p.decode(out[0][inputs['input_ids'].shape[-1]:], skip_special_tokens=True)
    return text, time.time() - t, int(out.shape[-1] - inputs['input_ids'].shape[-1])
