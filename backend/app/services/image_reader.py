from PIL import Image, ImageSequence
from .ocr import ocr_image


def read_image(path: str):
    """JPG / PNG / TIFF (multi-frame TIFF = multiple pages)."""
    pages, warnings = [], []
    try:
        img = Image.open(path)
        img.load()
    except Exception as e:
        raise ValueError(f"Corrupted or unreadable image: {e}")

    for n, frame in enumerate(ImageSequence.Iterator(img), start=1):
        try:
            text, conf = ocr_image(frame.copy())
            pages.append({"page": n, "method": "ocr", "text": text, "confidence": conf})
            if conf < 60:
                warnings.append(f"Page {n}: low OCR confidence ({conf})")
        except Exception as e:
            warnings.append(f"Page {n} failed: {e}")
            pages.append({"page": n, "method": "failed", "text": "", "confidence": 0.0})
    return pages, warnings
