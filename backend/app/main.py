"""REST API: upload, status, results, search, corrections, reprocess."""
import os
import re
import uuid
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import worker
from .db import Document, Invoice, get_db, init_db
from .services.processor import ALLOWED, MAX_BYTES
from .services.search import embed, invoice_search_text, keyword_search, semantic_search
from .services.validator import validate_invoice

UPLOAD_DIR = "data/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


@asynccontextmanager
async def lifespan(app):
    init_db()
    worker.start_workers()
    yield


app = FastAPI(title="Document Intelligence API", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

INV_FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
              "subtotal", "tax", "total", "currency", "line_items"]


def doc_dict(d):
    return {"id": d.id, "filename": d.filename, "file_type": d.file_type,
            "status": d.status, "error": d.error, "page_count": d.page_count,
            "seconds": d.seconds, "warnings": d.warnings or [],
            "invoice_count": len(d.invoices),
            "needs_review": any(i.needs_review for i in d.invoices),
            "created_at": d.created_at, "updated_at": d.updated_at}


def inv_dict(i):
    out = {"id": i.id, "document_id": i.document_id}
    for f in INV_FIELDS:
        out[f] = getattr(i, f)
    out.update(confidence=i.confidence or {},
               ungrounded_fields=i.ungrounded_fields or [],
               validation_issues=i.validation_issues or [],
               needs_review=i.needs_review, corrected=i.corrected)
    return out


def get_doc(db, doc_id):
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/api/documents/upload", status_code=202)
async def upload(files: List[UploadFile] = File(...), db: Session = Depends(get_db)):
    results = []
    for f in files:
        name = os.path.basename(f.filename or "file")
        name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:200] or "file"
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOWED:
            results.append({"filename": name, "accepted": False,
                            "error": f"Unsupported file type: {ext or 'none'}"})
            continue
        path = os.path.join(UPLOAD_DIR, uuid.uuid4().hex + ext)
        size, too_big = 0, False
        with open(path, "wb") as out:
            while True:
                chunk = await f.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    too_big = True
                    break
                out.write(chunk)
        if too_big or size == 0:
            os.remove(path)
            results.append({"filename": name, "accepted": False,
                            "error": "File too large (max 100 MB)" if too_big else "File is empty"})
            continue
        doc = Document(filename=name, stored_path=path, file_type=ext.lstrip("."), status="queued")
        db.add(doc)
        db.commit()
        worker.add_history(db, doc.id, "uploaded", f"{size} bytes")
        worker.enqueue(doc.id)
        results.append({"id": doc.id, "filename": name, "accepted": True, "status": "queued"})
    return {"documents": results}



@app.get("/api/documents")
def list_documents(status: Optional[str] = None, file_type: Optional[str] = None,
                   limit: int = 50, offset: int = 0, db: Session = Depends(get_db)):
    docs = keyword_search(db, status=status, file_type=file_type,
                          limit=min(limit, 200), offset=offset)
    return {"documents": [doc_dict(d) for d in docs]}


@app.get("/api/documents/{doc_id}")
def document_status(doc_id: int, include_text: bool = False, db: Session = Depends(get_db)):
    doc = get_doc(db, doc_id)
    out = doc_dict(doc)
    out["pages"] = doc.pages or []
    out["history"] = [{"event": h.event, "detail": h.detail, "at": h.created_at}
                      for h in doc.history]
    if include_text:
        out["full_text"] = doc.full_text
    return out


@app.get("/api/documents/{doc_id}/results")
def document_results(doc_id: int, db: Session = Depends(get_db)):
    doc = get_doc(db, doc_id)
    return {"document": doc_dict(doc), "invoices": [inv_dict(i) for i in doc.invoices]}


@app.get("/api/search")
def search(q: Optional[str] = None, mode: str = "keyword",
           supplier: Optional[str] = None, customer: Optional[str] = None,
           invoice_number: Optional[str] = None, status: Optional[str] = None,
           file_type: Optional[str] = None, needs_review: Optional[bool] = None,
           date_from: Optional[str] = None, date_to: Optional[str] = None,
           min_total: Optional[float] = None, max_total: Optional[float] = None,
           limit: int = 20, db: Session = Depends(get_db)):
    limit = min(limit, 100)
    if mode == "semantic":
        if not (q or "").strip():
            raise HTTPException(400, "q is required for semantic search")
        hits = semantic_search(db, q, limit=limit)
        return {"mode": "semantic",
                "results": [{**doc_dict(d), "score": s} for d, s in hits]}
    docs = keyword_search(db, q=q, supplier=supplier, customer=customer,
                          invoice_number=invoice_number, status=status,
                          file_type=file_type, needs_review=needs_review,
                          date_from=date_from, date_to=date_to,
                          min_total=min_total, max_total=max_total, limit=limit)
    return {"mode": "keyword", "results": [doc_dict(d) for d in docs]}


class InvoiceUpdate(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    customer_name: Optional[str] = None
    subtotal: Optional[float] = None
    tax: Optional[float] = None
    total: Optional[float] = None
    currency: Optional[str] = None
    line_items: Optional[List[dict]] = None


@app.patch("/api/invoices/{invoice_id}")
def correct_invoice(invoice_id: int, body: InvoiceUpdate, db: Session = Depends(get_db)):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(400, "No fields to update")
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise HTTPException(404, "Invoice not found")
    for k, v in fields.items():
        if isinstance(v, str):
            v = v.strip() or None
        if k == "currency" and v:
            v = v.upper()
        setattr(inv, k, v)

    cur = {f: getattr(inv, f) for f in INV_FIELDS}
    conf = dict(inv.confidence or {})
    for k in fields:
        conf[k] = 1.0  # a human checked this value
    cur["confidence"] = conf
    cur["ungrounded_fields"] = [f for f in (inv.ungrounded_fields or [])
                                if f.split(".")[0].split("[")[0] not in fields]
    others = (db.query(Invoice)
              .filter(Invoice.id != inv.id, Invoice.invoice_number.isnot(None)).all())
    prev = [{"invoice_number": o.invoice_number, "supplier_name": o.supplier_name,
             "total": o.total, "invoice_date": o.invoice_date} for o in others]
    v = validate_invoice(cur, prev)

    inv.confidence = conf
    inv.ungrounded_fields = cur["ungrounded_fields"]
    inv.validation_issues = v["validation_issues"]
    inv.needs_review = v["needs_review"]
    inv.corrected = True
    inv.embedding = embed(invoice_search_text(inv))
    db.commit()

    doc = inv.document
    if doc.status in ("completed", "needs_review"):
        doc.status = "needs_review" if any(i.needs_review for i in doc.invoices) else "completed"
        db.commit()
    worker.add_history(db, doc.id, "corrected", "fields: " + ", ".join(fields))
    return inv_dict(inv)


@app.post("/api/documents/{doc_id}/reprocess", status_code=202)
def reprocess(doc_id: int, db: Session = Depends(get_db)):
    doc = get_doc(db, doc_id)
    if doc.status in ("queued", "processing"):
        raise HTTPException(409, "Document is already being processed")
    if not doc.stored_path or not os.path.exists(doc.stored_path):
        raise HTTPException(410, "Original file is no longer on the server")
    worker.requeue(doc_id)
    return {"id": doc_id, "status": "queued"}


@app.post("/api/documents/reprocess-failed", status_code=202)
def reprocess_failed(db: Session = Depends(get_db)):
    ids = [d.id for d in db.query(Document).filter(Document.status == "failed").all()
           if d.stored_path and os.path.exists(d.stored_path)]
    for i in ids:
        worker.requeue(i)
    return {"requeued": ids}


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = get_doc(db, doc_id)
    if doc.status in ("queued", "processing"):
        raise HTTPException(409, "Document is being processed")
    path = doc.stored_path
    db.delete(doc)
    db.commit()
    if path and os.path.exists(path):
        os.remove(path)
    return {"deleted": doc_id}


@app.get("/api/stats")
def stats(db: Session = Depends(get_db)):
    rows = db.query(Document.status, func.count(Document.id)).group_by(Document.status).all()
    counts = {s: c for s, c in rows}
    total = sum(counts.values())
    ok = counts.get("completed", 0) + counts.get("needs_review", 0)
    avg = db.query(func.avg(Document.seconds)).scalar()
    return {"total_documents": total, "by_status": counts,
            "success_rate_pct": round(100 * ok / total, 1) if total else None,
            "failure_rate_pct": round(100 * counts.get("failed", 0) / total, 1) if total else None,
            "avg_read_seconds": round(avg, 2) if avg else None}