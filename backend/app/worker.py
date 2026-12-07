"""Background processing: queue -> read/OCR -> AI extract -> validate -> save."""
import logging
import os
import queue
import threading

from .db import Document, Invoice, ProcessingHistory, SessionLocal
from .services.processor import process_file
from .services.extractor import extract_invoices
from .services.validator import validate_invoice
from .services.search import embed, invoice_search_text

log = logging.getLogger("worker")
WORKERS = int(os.getenv("WORKER_THREADS", "2"))

_q = queue.Queue()
_pending = set()
_lock = threading.Lock()
_started = False


def add_history(db, doc_id, event, detail=""):
    db.add(ProcessingHistory(document_id=doc_id, event=event, detail=str(detail)[:2000]))
    db.commit()


def enqueue(doc_id):
    """Put a document on the queue. Same document is never queued twice."""
    with _lock:
        if doc_id in _pending:
            return False
        _pending.add(doc_id)
    _q.put(doc_id)
    return True


def requeue(doc_id):
    """Used by the reprocess API: reset status and queue again."""
    db = SessionLocal()
    try:
        doc = db.get(Document, doc_id)
        if doc is None:
            return False
        doc.status = "queued"
        doc.error = None
        db.commit()
        add_history(db, doc_id, "requeued", "Reprocess requested")
    finally:
        db.close()
    enqueue(doc_id)
    return True


def _previous_invoices(db, doc_id):
    """Invoices from OTHER documents, used for duplicate detection."""
    rows = (db.query(Invoice)
            .filter(Invoice.document_id != doc_id, Invoice.invoice_number.isnot(None))
            .all())
    return [{"invoice_number": r.invoice_number, "supplier_name": r.supplier_name,
             "total": r.total, "invoice_date": r.invoice_date} for r in rows]



def _fail(db, doc, message):
    doc.status = "failed"
    doc.error = str(message)[:2000]
    db.commit()
    add_history(db, doc.id, "failed", message)


def process_document(doc_id):
    db = SessionLocal()
    try:
        doc = db.get(Document, doc_id)
        if doc is None:
            return
        doc.status = "processing"
        doc.error = None
        db.commit()
        add_history(db, doc_id, "processing_started", doc.filename)

        # 1) read text (digital PDF / OCR / spreadsheet)
        res = process_file(doc.stored_path)
        doc.sha256 = res["sha256"]
        doc.page_count = len(res["pages"])
        doc.full_text = res["full_text"]
        doc.pages = [{k: v for k, v in p.items() if k != "text"} for p in res["pages"]]
        doc.warnings = list(res["warnings"])
        doc.seconds = res["seconds"]
        db.commit()
        if res["status"] == "failed":
            _fail(db, doc, res["error"])
            return
        add_history(db, doc_id, "text_extracted",
                    f"{len(res['pages'])} pages, {len(res['full_text'])} chars, {res['seconds']}s")

        # 2) AI extraction
        ext = extract_invoices(res["pages"])
        warnings = list(doc.warnings) + ext["warnings"]
        if not ext["invoices"] and ext["warnings"]:
            doc.warnings = warnings
            _fail(db, doc, "AI extraction failed: " + "; ".join(ext["warnings"])[:1500])
            return
        if not ext["invoices"]:
            warnings.append("No invoices found in this document")
        add_history(db, doc_id, "ai_extracted", f"{len(ext['invoices'])} invoice(s)")

        # 3) validate + save
        seen = _previous_invoices(db, doc_id)
        db.query(Invoice).filter(Invoice.document_id == doc_id).delete()
        any_review = res["status"] == "partial"
        texts = [doc.filename]
        for raw in ext["invoices"]:
            v = validate_invoice(raw, seen)
            seen.append(raw)
            row = Invoice(
                document_id=doc_id,
                invoice_number=v.get("invoice_number"),
                invoice_date=v.get("invoice_date"),
                supplier_name=v.get("supplier_name"),
                customer_name=v.get("customer_name"),
                subtotal=v.get("subtotal"), tax=v.get("tax"), total=v.get("total"),
                currency=v.get("currency"),
                line_items=v.get("line_items"),
                confidence=v.get("confidence"),
                ungrounded_fields=v.get("ungrounded_fields"),
                validation_issues=v.get("validation_issues"),
                needs_review=v["needs_review"],
            )
            st = invoice_search_text(row)
            row.embedding = embed(st)
            texts.append(st)
            db.add(row)
            any_review = any_review or v["needs_review"]

        doc.embedding = embed(" ".join(texts) + " " + (doc.full_text or "")[:3000])
        doc.warnings = warnings
        doc.status = "needs_review" if any_review else "completed"
        db.commit()
        add_history(db, doc_id, doc.status, f"{len(ext['invoices'])} invoice(s) saved")
    except Exception as e:
        db.rollback()
        log.exception("job %s crashed", doc_id)
        try:
            doc = db.get(Document, doc_id)
            if doc is not None:
                _fail(db, doc, f"Unexpected error: {e}")
        except Exception:
            db.rollback()
    finally:
        db.close()


def _loop():
    while True:
        doc_id = _q.get()
        try:
            process_document(doc_id)
        except Exception:
            log.exception("worker loop error")
        finally:
            with _lock:
                _pending.discard(doc_id)
            _q.task_done()


def start_workers():
    """Start threads once, and resume documents left queued/processing after a restart."""
    global _started
    with _lock:
        if _started:
            return
        _started = True
    for n in range(WORKERS):
        threading.Thread(target=_loop, name=f"worker-{n}", daemon=True).start()
    db = SessionLocal()
    try:
        stuck = db.query(Document).filter(Document.status.in_(["queued", "processing"])).all()
        ids = [d.id for d in stuck]
    finally:
        db.close()
    for i in ids:
        enqueue(i)