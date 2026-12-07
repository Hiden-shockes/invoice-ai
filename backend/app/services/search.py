"""Search: keyword filtering + semantic (embedding) search."""
import hashlib
import math
import os
import re

from dotenv import load_dotenv
from sqlalchemy import and_, or_

from ..db import Document, Invoice

load_dotenv()
EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
EMBED_DIMS = 768
HASH_DIMS = 256
_client = None


def _get_client():
    global _client
    if _client is None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            return None
        from google import genai
        _client = genai.Client(api_key=key)
    return _client


def _normalize(vec):
    n = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / n for x in vec]


def hash_embed(text):
    """Offline fallback: signed word-hash vector. No API needed."""
    vec = [0.0] * HASH_DIMS
    for tok in re.findall(r"\w+", (text or "").lower()):
        h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
        vec[h % HASH_DIMS] += 1.0 if (h >> 8) & 1 else -1.0
    return _normalize(vec)


def gemini_embed(text):
    client = _get_client()
    if client is None or not (text or "").strip():
        return None
    try:
        from google.genai import types
        r = client.models.embed_content(
            model=EMBED_MODEL,
            contents=text[:8000],
            config=types.EmbedContentConfig(output_dimensionality=EMBED_DIMS),
        )
        return _normalize(list(r.embeddings[0].values))
    except Exception:
        return None


def embed(text):
    return gemini_embed(text) or hash_embed(text)


def cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def invoice_search_text(inv):
    """One searchable sentence per invoice (ORM Invoice object)."""
    parts = [inv.invoice_number, inv.supplier_name, inv.customer_name,
             inv.invoice_date, inv.currency,
             str(inv.total) if inv.total is not None else None]
    for li in inv.line_items or []:
        parts.append(li.get("description"))
    return " ".join(str(p) for p in parts if p)



def keyword_search(db, q=None, supplier=None, customer=None, invoice_number=None,
                   status=None, file_type=None, needs_review=None,
                   date_from=None, date_to=None, min_total=None, max_total=None,
                   limit=50, offset=0):
    query = db.query(Document)
    if status:
        query = query.filter(Document.status == status)
    if file_type:
        query = query.filter(Document.file_type == file_type.lower().lstrip("."))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(
            Document.filename.ilike(like),
            Document.full_text.ilike(like),
            Document.invoices.any(or_(
                Invoice.invoice_number.ilike(like),
                Invoice.supplier_name.ilike(like),
                Invoice.customer_name.ilike(like))),
        ))
    conds = []
    if supplier:
        conds.append(Invoice.supplier_name.ilike(f"%{supplier}%"))
    if customer:
        conds.append(Invoice.customer_name.ilike(f"%{customer}%"))
    if invoice_number:
        conds.append(Invoice.invoice_number.ilike(f"%{invoice_number}%"))
    if needs_review is not None:
        conds.append(Invoice.needs_review == needs_review)
    if date_from:
        conds.append(Invoice.invoice_date >= date_from)
    if date_to:
        conds.append(Invoice.invoice_date <= date_to)
    if min_total is not None:
        conds.append(Invoice.total >= min_total)
    if max_total is not None:
        conds.append(Invoice.total <= max_total)
    if conds:
        query = query.filter(Document.invoices.any(and_(*conds)))
    return query.order_by(Document.id.desc()).offset(offset).limit(limit).all()


def semantic_search(db, q, limit=10, min_score=0.2):
    """Meaning-based search. Returns list of (Document, score)."""
    if not (q or "").strip():
        return []
    q_gem = gemini_embed(q)
    q_hash = hash_embed(q)
    scored = []
    docs = db.query(Document).filter(Document.embedding.isnot(None)).limit(5000).all()
    for d in docs:
        vec = d.embedding
        qv = q_gem if (q_gem and len(vec) == len(q_gem)) else q_hash
        s = cosine(qv, vec)
        if s >= min_score:
            scored.append((d, round(s, 4)))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:limit]