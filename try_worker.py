import time
from backend.app.db import init_db, SessionLocal, Document
from backend.app import worker

init_db()
db = SessionLocal()
doc = Document(filename="invoice.png", stored_path="data/samples/invoice.png", file_type="png")
db.add(doc)
db.commit()

worker.start_workers()
worker.enqueue(doc.id)

for _ in range(60):
    time.sleep(2)
    db.expire_all()
    d = db.get(Document, doc.id)
    print("status:", d.status)
    if d.status not in ("queued", "processing"):
        break

for h in d.history:
    print(" -", h.event, h.detail)
for i in d.invoices:
    print(i.invoice_number, i.supplier_name, i.total, "review:", i.needs_review, "emb:", len(i.embedding or []))