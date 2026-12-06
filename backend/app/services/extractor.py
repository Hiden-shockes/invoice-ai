import json
import os
import re
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .prompts import SYSTEM_PROMPT, build_prompt

load_dotenv()
MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
CHUNK_CHARS = 12000
STR_FIELDS = ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency")
NUM_FIELDS = ("subtotal", "tax", "total")

_client = None


def _get_client():
    global _client
    if _client is None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY missing in .env")
        _client = genai.Client(api_key=key)
    return _client


def _call_llm(prompt: str):
    client = _get_client()
    last = None
    for attempt in range(4):  # retry for rate limits / temporary errors
        try:
            resp = client.models.generate_content(
                model=MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0,
                    response_mime_type="application/json",
                ),
            )
            return json.loads(resp.text)
        except Exception as e:
            last = e
            time.sleep(2 ** attempt)
    raise RuntimeError(f"LLM call failed: {last}")


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d.\-]", "", str(v).replace(",", ""))
    try:
        return float(s)
    except ValueError:
        return None


def _str(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _normalize(raw: dict) -> dict:
    out = {k: _str(raw.get(k)) for k in STR_FIELDS}
    if out["currency"]:
        out["currency"] = out["currency"].upper()
    for k in NUM_FIELDS:
        out[k] = _num(raw.get(k))
    items = []
    for li in raw.get("line_items") or []:
        if not isinstance(li, dict):
            continue
        items.append({
            "description": _str(li.get("description")),
            "quantity": _num(li.get("quantity")),
            "unit_price": _num(li.get("unit_price")),
            "amount": _num(li.get("amount")),
        })
    out["line_items"] = items
    out["confidence"] = raw.get("confidence") if isinstance(raw.get("confidence"), dict) else {}
    out["notes"] = _str(raw.get("notes"))
    return out


def _numbers_in(text: str) -> set:
    nums = set()
    for m in re.findall(r"\d[\d,]*\.?\d*", text):
        try:
            nums.add(round(float(m.replace(",", "")), 2))
        except ValueError:
            pass
    return nums


def _ground(inv: dict, text: str) -> list:
    """Anti-hallucination check: every value must really appear in the source text."""
    bad = []
    norm = re.sub(r"\s+", " ", text).lower()
    for k in ("invoice_number", "supplier_name", "customer_name"):
        v = inv.get(k)
        if v and re.sub(r"\s+", " ", v).lower() not in norm:
            bad.append(k)
    nums = _numbers_in(text)
    for k in NUM_FIELDS:
        v = inv.get(k)
        if v is not None and round(v, 2) not in nums:
            bad.append(k)
    for i, li in enumerate(inv["line_items"]):
        for k in ("quantity", "unit_price", "amount"):
            v = li.get(k)
            if v is not None and round(v, 2) not in nums:
                bad.append(f"line_items[{i}].{k}")
    return bad


def _chunks(pages: list) -> list:
    chunks, cur = [], ""
    for p in pages:
        t = p.get("text") or ""
        if not t.strip():
            continue
        if cur and len(cur) + len(t) > CHUNK_CHARS:
            chunks.append(cur)
            cur = ""
        cur += t + "\n\n"
    if cur.strip():
        chunks.append(cur)
    return chunks


def extract_invoices(pages: list) -> dict:
    invoices, warnings = [], []
    for n, chunk in enumerate(_chunks(pages), start=1):
        try:
            data = _call_llm(build_prompt(chunk))
        except Exception as e:
            warnings.append(f"Chunk {n} failed: {e}")
            continue
        items = data.get("invoices") if isinstance(data, dict) else data
        for raw in items or []:
            if isinstance(raw, dict):
                inv = _normalize(raw)
                inv["ungrounded_fields"] = _ground(inv, chunk)
                invoices.append(inv)
    return {"invoices": invoices, "warnings": warnings}
