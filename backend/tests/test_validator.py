from backend.app.services.validator import validate_invoice, validate_batch

GOOD = {
    "invoice_number": "INV-1001",
    "invoice_date": "2026-12-01",
    "supplier_name": "ABC Traders Ltd",
    "customer_name": "XYZ Company",
    "subtotal": 130.0,
    "tax": 13.0,
    "total": 143.0,
    "currency": "USD",
    "line_items": [
        {"description": "Item A", "quantity": 2, "unit_price": 50.0, "amount": 100.0},
        {"description": "Item B", "quantity": 1, "unit_price": 30.0, "amount": 30.0},
    ],
    "confidence": {"invoice_number": 0.99, "total": 0.98},
    "ungrounded_fields": [],
}

def codes(r):
    return [i["code"] for i in r["validation_issues"]]

def test_good_invoice_passes():
    r = validate_invoice(GOOD)
    assert r["validation_passed"] and not r["needs_review"]

def test_missing_invoice_number():
    r = validate_invoice({**GOOD, "invoice_number": None})
    assert "MISSING_FIELD" in codes(r) and r["needs_review"]

def test_missing_multiple_fields():
    r = validate_invoice({**GOOD, "supplier_name": None, "currency": None})
    assert codes(r).count("MISSING_FIELD") == 2

def test_invalid_date():
    assert "INVALID_DATE_FORMAT" in codes(validate_invoice({**GOOD, "invoice_date": "01/12/2026"}))

def test_invalid_currency():
    assert "INVALID_CURRENCY" in codes(validate_invoice({**GOOD, "currency": "$"}))

def test_total_mismatch():
    r = validate_invoice({**GOOD, "total": 999.0})
    assert "MATH_TOTAL_MISMATCH" in codes(r) and r["needs_review"]

def test_subtotal_mismatch():
    assert "MATH_SUBTOTAL_MISMATCH" in codes(validate_invoice({**GOOD, "subtotal": 200.0}))

def test_line_item_math():
    items = [{"description": "X", "quantity": 2, "unit_price": 50.0, "amount": 999.0}]
    assert "LINE_ITEM_MATH" in codes(validate_invoice({**GOOD, "line_items": items}))

def test_rounding_tolerance():
    assert "MATH_TOTAL_MISMATCH" not in codes(validate_invoice({**GOOD, "total": 143.01}))

def test_negative_total():
    assert "NEGATIVE_VALUE" in codes(validate_invoice({**GOOD, "total": -143.0}))

def test_duplicate_detected():
    res = validate_batch([GOOD, {**GOOD, "customer_name": "Someone Else"}])
    assert "DUPLICATE_INVOICE" in codes(res[1])

def test_no_false_duplicate():
    res = validate_batch([GOOD, {**GOOD, "invoice_number": "INV-9999", "total": 500.0}])
    assert "DUPLICATE_INVOICE" not in codes(res[1])

def test_hallucinated_field():
    r = validate_invoice({**GOOD, "ungrounded_fields": ["supplier_name"]})
    assert "HALLUCINATED_VALUE" in codes(r) and r["needs_review"]

def test_low_confidence_warning():
    r = validate_invoice({**GOOD, "confidence": {"invoice_number": 0.4}})
    assert "LOW_AI_CONFIDENCE" in codes(r)
    assert not r["needs_review"]

def test_empty_invoice_never_crashes():
    r = validate_invoice({})
    assert r["needs_review"]