import pymupdf
from PIL import Image
from .ocr import ocr_image

MIN_CHARS = 30  # fewer characters than this on a page = treat as scanned


def read_pdf(path: str):
    """Digital pages -> direct text. Scanned pages -> OCR. Page by page (safe for 1000 pages)."""
    try:
        doc = pymupdf.open(path)
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable PDF: {e}")
    if doc.needs_pass:
        raise ValueError("PDF is password protected")

    pages, warnings = [], []
    for i in range(len(doc)):
        try:
            page = doc[i]
            text = page.get_text("text").strip()
            if len(text) >= MIN_CHARS:
                pages.append({"page": i + 1, "method": "digital", "text": text, "confidence": 100.0})
            else:
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                text, conf = ocr_image(img)
                pages.append({"page": i + 1, "method": "ocr", "text": text, "confidence": conf})
                if conf < 60:
                    warnings.append(f"Page {i + 1}: low OCR confidence ({conf})")
        except Exception as e:
            warnings.append(f"Page {i + 1} failed: {e}")
            pages.append({"page": i + 1, "method": "failed", "text": "", "confidence": 0.0})
    doc.close()
    return pages, warnings
