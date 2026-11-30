"""List (and with --extract, safely extract) the nested zips of the corpus into their own directory."""
import json, os, sys, zipfile
sys.stdout.reconfigure(encoding="utf-8")
root, inv, out = sys.argv[1], sys.argv[2], sys.argv[3]
extract = "--extract" in sys.argv
rows = json.load(open(inv, encoding="utf-8"))
for r in rows:
    if r["ext"] != ".zip":
        continue
    path = os.path.join(root, r["rel"])
    try:
        z = zipfile.ZipFile(path)
    except Exception as e:
        print("BAD", r["rel"], e)
        continue
    names = [n for n in z.namelist() if not n.startswith("__MACOSX") and not n.endswith("/")]
    print(r["rel"], len(names))
    for n in names[:40]:
        print("   ", n)
    if extract:
        dest = os.path.join(out, os.path.splitext(r["rel"].replace("\\", "/").replace("/", "__"))[0])
        os.makedirs(dest, exist_ok=True)
        for info in z.infolist():
            n = info.filename
            if n.startswith("__MACOSX") or n.endswith("/"):
                continue
            # 只取文件名本身，防止 ../ 之类的路径跳出目标目录。
            safe = os.path.basename(n.replace("\\", "/"))
            if not safe or os.path.splitext(safe)[1].lower() not in (".pdf", ".doc", ".docx"):
                continue
            target = os.path.join(dest, safe)
            if info.file_size > 200 * 1024 * 1024:
                continue
            with z.open(info) as src, open(target, "wb") as dst:
                dst.write(src.read())
