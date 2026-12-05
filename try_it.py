import glob, json
from backend.app.services.processor import process_file

for path in sorted(glob.glob("data/samples/*")):
    r = process_file(path)
    print(f"{r['filename']:15} {r['status']:8} {r['seconds']:>5}s  pages={len(r['pages'])}  "
          f"chars={len(r['full_text'])}  err={r['error']}")
