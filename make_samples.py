import os, pymupdf, pandas as pd
from PIL import Image, ImageDraw, ImageFont

os.makedirs("data/samples", exist_ok=True)
INV = ["INVOICE", "Invoice No: INV-1001", "Date: 2026-12-01", "Supplier: ABC Traders Ltd",
       "Customer: XYZ Company", "Item A  2 x 50.00 = 100.00", "Item B  1 x 30.00 = 30.00",
       "Subtotal: 130.00", "Tax: 13.00", "Total: 143.00 USD"]

# digital PDF
d = pymupdf.open(); p = d.new_page()
p.insert_text((72, 72), "\n".join(INV), fontsize=14); d.save("data/samples/digital.pdf")

# image (for OCR) + scanned-style PDF
img = Image.new("RGB", (900, 600), "white"); dr = ImageDraw.Draw(img)
try: f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 28)
except Exception: f = ImageFont.load_default()
for i, line in enumerate(INV): dr.text((40, 30 + i * 50), line, fill="black", font=f)
img.save("data/samples/invoice.png"); img.save("data/samples/invoice.jpg")
img.save("data/samples/invoice.tiff")
d = pymupdf.open(); p = d.new_page(); p.insert_image(p.rect, filename="data/samples/invoice.png")
d.save("data/samples/scanned.pdf")

# excel with 2 sheets + csv
rows = pd.DataFrame({"Invoice": ["INV-1", "INV-2"], "Total": [100, 250.5]})
with pd.ExcelWriter("data/samples/multi.xlsx") as w:
    rows.to_excel(w, sheet_name="Jan", index=False)
    rows.to_excel(w, sheet_name="Feb", index=False)
rows.to_csv("data/samples/data.csv", index=False)

# broken files
open("data/samples/corrupt.pdf", "wb").write(b"this is not a pdf")
open("data/samples/empty.csv", "wb").write(b"")
open("data/samples/virus.exe", "wb").write(b"MZ")
print("samples created")
