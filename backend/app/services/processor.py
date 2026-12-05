import hashlib
import os
import time

from .pdf_reader import read_pdf
from .image_reader import read_image
from .spreadsheet_reader import read_csv, read_excel

ALLOWED = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".xlsx", ".xls", ".csv"}
MAX_BYTES = 100 * 1024 * 1024  # 100 MB


def file_hash(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def process_file(path: str) -> dict:
    """Always returns a dict. status = success | partial | failed."""
    start = time.time()
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    result = {"filename": name, "file_type": ext.lstrip("."), "status": "failed",
              "sha256": None, "pages": [], "full_text": "", "sheets": {},
              "warnings": [], "error": None, "seconds": 0.0}
    try:
        if ext not in ALLOWED:
            raise ValueError(f"Unsupported file type: {ext or 'none'}")
        size = os.path.getsize(path)
        if size == 0:
            raise ValueError("File is empty")
        if size > MAX_BYTES:
            raise ValueError("File too large (max 100 MB)")
        result["sha256"] = file_hash(path)

        sheets = {}
        if ext == ".pdf":
            pages, warnings = read_pdf(path)
        elif ext in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
            pages, warnings = read_image(path)
        elif ext == ".csv":
            pages, warnings, sheets = read_csv(path)
        else:
            pages, warnings, sheets = read_excel(path)

        result["pages"] = pages
        result["warnings"] = warnings
        result["sheets"] = sheets
        result["full_text"] = "\n\n".join(p["text"] for p in pages if p["text"])

        failed = sum(1 for p in pages if p["method"] == "failed")
        if not result["full_text"].strip():
            raise ValueError("No text could be extracted")
        result["status"] = "partial" if failed else "success"
    except Exception as e:
        result["status"] = "failed"
        result["error"] = str(e)
    result["seconds"] = round(time.time() - start, 2)
    return result
