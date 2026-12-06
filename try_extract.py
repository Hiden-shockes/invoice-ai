import json, sys
from backend.app.services.processor import process_file
from backend.app.services.extractor import extract_invoices

files = sys.argv[1:] or ["data/samples/digital.pdf", "data/samples/scanned.pdf",
                         "data/samples/invoice.png", "data/samples/multi.xlsx"]
for path in files:
    r = process_file(path)
    print("=====", path, r["status"])
    if r["status"] == "failed":
        print("read error:", r["error"]); continue
    out = extract_invoices(r["pages"])
    print(json.dumps(out, indent=2, ensure_ascii=False))
