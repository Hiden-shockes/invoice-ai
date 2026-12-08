# invoice-ai
AI Document Intelligence System

Upload invoices (PDF, JPG, PNG, TIFF, XLSX, XLS, CSV), extract structured data with OCR and an LLM, validate it, and search it through a REST API and a React interface.

Architecture

    React (Vite)  -->  FastAPI REST API  -->  SQLite/PostgreSQL
                            |
                    Background worker queue (2 threads)
                            |
       File reader (PyMuPDF / Tesseract OCR / pandas)
                            |
       LLM extraction (Gemini) + grounding check
                            |
       Validation engine  -->  Embeddings for semantic search

Pipeline

1. Reader: digital PDFs use direct text extraction. Scanned pages and images (JPG, PNG, multi-frame TIFF) go through image cleanup and Tesseract OCR with confidence scores. XLSX/XLS/CSV are parsed with pandas (all sheets, several encodings). Corrupt, empty, password-protected, unsupported and oversized files return a clear error and never crash the worker.
2. Extraction: Gemini returns JSON (invoice number, date, supplier, customer, subtotal, tax, total, currency, line items, confidence). The prompt forbids inventing values, so missing data is null. Every value is checked against the source text. Values not found there are listed in ungrounded_fields and flagged for review.
3. Validation: missing fields, date and currency format, negative or huge values, subtotal + tax = total, line items sum = subtotal, quantity x price = amount, low AI confidence, ungrounded values, duplicate invoices. Any error sets needs_review.
4. Storage and search: keyword filters (supplier, customer, invoice number, status, date range, total range) and semantic search using Gemini embeddings (hash-vector fallback if the API is unavailable).

Database schema

• documents: id, filename, stored_path, file_type, sha256, status, error, page_count, full_text, pages, warnings, seconds, embedding, created_at, updated_at
• invoices: id, document_id (FK), invoice_number, invoice_date, supplier_name, customer_name, subtotal, tax, total, currency, line_items, confidence, ungrounded_fields, validation_issues, needs_review, corrected, embedding
• processing_history: id, document_id (FK), event, detail, created_at

API

• POST /api/documents/upload (multiple files, returns 202, processed in background)
• GET /api/documents, GET /api/documents/{id} (status and history), GET /api/documents/{id}/results
• GET /api/search?q=...&mode=keyword|semantic
• PATCH /api/invoices/{id} (manual correction, re-validates)
• POST /api/documents/{id}/reprocess, POST /api/documents/reprocess-failed
• DELETE /api/documents/{id}, GET /api/stats, GET /health
• Interactive docs at /docs

Setup

    sudo apt-get install -y tesseract-ocr poppler-utils
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    printf "GEMINI_API_KEY=your_key\nGEMINI_MODEL=gemini-3.5-flash-lite\n" > .env
    python -m uvicorn backend.app.main:app --port 8000
    cd frontend && npm install && npm run dev

Open http://localhost:5173. Set DATABASE_URL in .env to use PostgreSQL instead of SQLite.

Design decisions

• Background queue uses Python threads instead of Redis/BullMQ because the project was built in a browser-only environment. Stuck jobs are resumed on restart. For production, replace the queue in worker.py with Redis.
• SQLite by default, PostgreSQL by changing one environment variable. Embeddings are stored as JSON and compared in Python, which is fine for thousands of documents but needs pgvector or a vector database at larger scale.
• Security: upload type and size limits (100 MB), sanitized file names, API key kept in .env (git-ignored). Not yet implemented: authentication and rate limiting.

Testing

Automated tests are in backend/tests (validation engine). Run: python -m pytest backend/tests -v

Known gaps: tests for OCR, spreadsheet parsing, extraction and API endpoints, and a labeled-dataset accuracy evaluation, are not finished yet. No accuracy figures are claimed in this README.

AI prompts

Extraction prompts are in backend/app/services/prompts.py.

AI-assisted development disclosure

This project was built with the help of an AI assistant (Infinall Chat), which provided guidance and code. I ran, tested and debugged the code in GitHub Codespaces and I am responsible for the submission.