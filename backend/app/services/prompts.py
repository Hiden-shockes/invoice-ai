SYSTEM_PROMPT = """You are an accounting document extraction engine.
Extract invoice data ONLY from the provided text. Rules:
1. Never invent, guess or calculate values. If a field is not clearly present, return null.
2. Copy numbers exactly as printed. Output numbers as plain JSON numbers (no currency symbols, no thousands separators).
3. invoice_date must be formatted YYYY-MM-DD. If the date is ambiguous or unreadable, return null.
4. currency must be a 3-letter ISO code (USD, BDT, EUR...) only if it is printed (code or symbol). Otherwise null.
5. supplier_name is the company issuing the invoice. customer_name is the company or person billed.
6. The text may contain several invoices. Return one object per invoice.
7. If the text is not an invoice (for example a spreadsheet of other data), return an empty list.
8. For every extracted field give a confidence from 0 to 1. Use a low value if OCR text looks noisy or the value is unclear.
9. Spreadsheet rows are separated by newlines and cells by ' | '.
Return ONLY valid JSON."""

SCHEMA_HINT = """{
  "invoices": [
    {
      "invoice_number": string or null,
      "invoice_date": "YYYY-MM-DD" or null,
      "supplier_name": string or null,
      "customer_name": string or null,
      "subtotal": number or null,
      "tax": number or null,
      "total": number or null,
      "currency": string or null,
      "line_items": [
        {"description": string or null, "quantity": number or null,
         "unit_price": number or null, "amount": number or null}
      ],
      "confidence": {"invoice_number": 0-1, "invoice_date": 0-1, "supplier_name": 0-1,
                     "customer_name": 0-1, "subtotal": 0-1, "tax": 0-1, "total": 0-1, "currency": 0-1},
      "notes": string or null
    }
  ]
}"""


def build_prompt(text: str) -> str:
    return f"Extract all invoices from the document text below.\nOutput JSON in exactly this shape:\n{SCHEMA_HINT}\n\nDOCUMENT TEXT:\n\"\"\"\n{text}\n\"\"\""
