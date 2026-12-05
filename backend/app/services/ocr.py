import pytesseract
from PIL import Image, ImageOps, ImageFilter


def preprocess(img: Image.Image) -> Image.Image:
    """Poor quality images: rotate by EXIF, grayscale, upscale, contrast, denoise."""
    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    if min(img.size) < 1000:
        scale = 1000 / min(img.size)
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    img = ImageOps.autocontrast(img)
    img = img.filter(ImageFilter.MedianFilter(3))
    return img


def ocr_image(img: Image.Image):
    """Returns (text, average_confidence_0_to_100)."""
    img = preprocess(img)
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    lines, confs = {}, []
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        try:
            c = float(data["conf"][i])
            if c >= 0:
                confs.append(c)
        except ValueError:
            pass
    text = "\n".join(" ".join(w) for w in lines.values())
    conf = round(sum(confs) / len(confs), 1) if confs else 0.0
    return text.strip(), conf
