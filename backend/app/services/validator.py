"""Invoice validation engine: missing fields, math, duplicates, suspicious values."""
from dataclasses import dataclass, asdict
from typing import Any, Optional
import re

REQUIRED_FIELDS = ["invoice_number", "invoice_date", "supplier_name",
                   "customer_name", "subtotal", "tax", "total", "currency"]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
MAX_REASONABLE = 1_000_000_000
TOLERANCE = 0.02


@dataclass
class Issue:
    code: str
    severity: str            # "error" or "warning"
    field: Optional[str]
    message: str
    expected: Any = None
    actual: Any = None


def _r(v):
    return round(float(v), 2) if v is not None else None


def _close(a, b):
    if a is None or b is None:
        return True
    return abs(a - b) <= TOLERANCE


def check_missing(inv):
    return [Issue("MISSING_FIELD", "error", f, f"Required field '{f}' is missing.")
            for f in REQUIRED_FIELDS if inv.get(f) is None or str(inv.get(f)).strip() == ""]


def check_formats(inv):
    out = []
    d = inv.get("invoice_date")
    if d and not DATE_RE.match(str(d)):
        out.append(Issue("INVALID_DATE_FORMAT", "error", "invoice_date",
                         f"Date must be YYYY-MM-DD, got '{d}'.", actual=d))
    c = inv.get("currency")
    if c and not CURRENCY_RE.match(str(c)):
        out.append(Issue("INVALID_CURRENCY", "error", "currency",
                         f"Currency must be a 3-letter uppercase code, got '{c}'.", actual=c))
    return out


def check_values(inv):
    out = []
    for f in ("subtotal", "tax", "total"):
        v = inv.get(f)
        if v is None:
            continue
        if float(v) < 0:
            out.append(Issue("NEGATIVE_VALUE", "error", f, f"'{f}' is negative ({v}).", actual=v))
        if float(v) > MAX_REASONABLE:
            out.append(Issue("SUSPICIOUS_LARGE_VALUE", "warning", f,
                             f"'{f}' is unusually large ({v}).", actual=v))
    if inv.get("total") == 0 and inv.get("line_items"):
        out.append(Issue("ZERO_TOTAL_WITH_ITEMS", "warning", "total",
                         "Total is 0 but line items exist."))
    return out


def check_math(inv):
    out = []
    sub, tax, total = _r(inv.get("subtotal")), _r(inv.get("tax")), _r(inv.get("total"))
    if sub is not None and tax is not None and total is not None:
        exp = _r(sub + tax)
        if not _close(exp, total):
            out.append(Issue("MATH_TOTAL_MISMATCH", "error", "total",
                             f"subtotal {sub} + tax {tax} = {exp}, but total is {total}.",
                             expected=exp, actual=total))
    items = inv.get("line_items") or []
    amounts = [i.get("amount") for i in items if i.get("amount") is not None]
    if amounts and sub is not None:
        line_sum = _r(sum(amounts))
        if not _close(line_sum, sub):
            out.append(Issue("MATH_SUBTOTAL_MISMATCH", "error", "subtotal",
                             f"Line items add up to {line_sum}, but subtotal is {sub}.",
                             expected=line_sum, actual=sub))
    for idx, it in enumerate(items):
        q, p, a = it.get("quantity"), it.get("unit_price"), it.get("amount")
        if q is not None and p is not None and a is not None:
            exp = _r(q * p)
            if not _close(exp, _r(a)):
                out.append(Issue("LINE_ITEM_MATH", "warning", f"line_items[{idx}]",
                                 f"Line {idx + 1}: {q} x {p} = {exp}, but amount is {_r(a)}.",
                                 expected=exp, actual=_r(a)))
    return out


def check_confidence(inv):
    out = []
    for f, s in (inv.get("confidence") or {}).items():
        try:
            if float(s) < 0.5:
                out.append(Issue("LOW_AI_CONFIDENCE", "warning", f,
                                 f"Low AI confidence for '{f}' ({s}).", actual=s))
        except (TypeError, ValueError):
            pass
    return out


def check_grounding(inv):
    return [Issue("HALLUCINATED_VALUE", "error", f,
                  f"'{f}' was not found in the source text. It may be invented.")
            for f in (inv.get("ungrounded_fields") or [])]


def check_duplicates(inv, previous):
    num = str(inv.get("invoice_number") or "").strip().upper()
    if not num:
        return []
    sup = str(inv.get("supplier_name") or "").strip().lower()
    for idx, p in enumerate(previous):
        if str(p.get("invoice_number") or "").strip().upper() != num:
            continue
        same_supplier = sup != "" and sup == str(p.get("supplier_name") or "").strip().lower()
        same_amount = (p.get("total") is not None and inv.get("total") is not None
                       and _close(_r(p.get("total")), _r(inv.get("total"))))
        same_date = p.get("invoice_date") is not None and p.get("invoice_date") == inv.get("invoice_date")
        if same_supplier or (same_amount and same_date):
            return [Issue("DUPLICATE_INVOICE", "error", "invoice_number",
                          f"Invoice '{num}' looks like a duplicate of earlier record #{idx}.",
                          actual=num)]
    return []


def validate_invoice(inv, previous=None):
    issues = []
    for rule in (check_missing, check_formats, check_values, check_math,
                 check_confidence, check_grounding):
        issues += rule(inv)
    if previous:
        issues += check_duplicates(inv, previous)
    return {
        **inv,
        "validation_issues": [asdict(i) for i in issues],
        "needs_review": any(i.severity == "error" for i in issues),
        "validation_passed": len(issues) == 0,
    }


def validate_batch(invoices):
    seen, results = [], []
    for inv in invoices:
        results.append(validate_invoice(inv, seen))
        seen.append(inv)
    return results