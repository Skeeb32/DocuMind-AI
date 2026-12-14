from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fitz
from docx import Document as WordDocument
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from pydantic import BaseModel, Field

DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "documind.sqlite3"
MAX_BYTES = 25 * 1024 * 1024
ALLOWED = {".pdf", ".docx", ".txt", ".csv", ".xlsx", ".png", ".jpg", ".jpeg"}
app = FastAPI(title="DocuMind AI", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    document_ids: list[str] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    approved: bool
    corrected_extraction: dict[str, Any] | None = None
    comment: str = Field(default="", max_length=2000)


class EvidenceField(BaseModel):
    value: str | None = None
    confidence: float = Field(ge=0, le=1)
    verified: bool
    source: dict[str, Any] | None = None


class ExtractionEnvelope(BaseModel):
    schema_name: str = Field(alias="schema")
    fields: dict[str, EvidenceField]
    valid: bool

    model_config = {"populate_by_name": True}


def openai_completion(messages: list[dict[str, str]], *, json_mode: bool = False) -> str | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    payload: dict[str, Any] = {"model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"), "messages": messages, "temperature": 0.1}
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    request = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(payload).encode(),
                                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            return json.loads(response.read())["choices"][0]["message"]["content"]
    except Exception:
        return None


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


with db() as conn:
    conn.execute("""CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL,
        confidence REAL NOT NULL, text TEXT NOT NULL, pages TEXT NOT NULL, result TEXT NOT NULL,
        digest TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL, latency_ms REAL NOT NULL,
        bytes INTEGER NOT NULL, review INTEGER NOT NULL DEFAULT 0)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reviews (
        id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL, approved INTEGER NOT NULL,
        corrected_extraction TEXT, comment TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL)""")


def normalize(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text.replace("\x00", " ")).strip()


def extract_file(name: str, content: bytes) -> list[dict[str, Any]]:
    ext = Path(name).suffix.lower()
    if ext == ".pdf":
        with fitz.open(stream=content, filetype="pdf") as pdf:
            pages = [{"page": i + 1, "text": normalize(page.get_text())} for i, page in enumerate(pdf)]
        if not any(p["text"] for p in pages):
            try:
                import pytesseract
                from PIL import Image
                import io
                with fitz.open(stream=content, filetype="pdf") as pdf:
                    pages = [{"page": i + 1, "text": normalize(pytesseract.image_to_string(Image.open(io.BytesIO(page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes("png")))))} for i, page in enumerate(pdf)]
            except Exception:
                pages = [{"page": p["page"], "text": p["text"] or "[Scanned page: OCR unavailable. Install Tesseract to extract image-only PDFs.]"} for p in pages]
        return pages
    if ext == ".docx":
        doc = WordDocument(__import__("io").BytesIO(content))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            parts.extend(" | ".join(c.text.strip() for c in row.cells) for row in table.rows)
        return [{"page": 1, "text": normalize("\n".join(parts))}]
    if ext == ".xlsx":
        book = load_workbook(__import__("io").BytesIO(content), read_only=True, data_only=True)
        pages = []
        for i, sheet in enumerate(book.worksheets, 1):
            rows = [" | ".join(str(c) if c is not None else "" for c in row) for row in sheet.iter_rows(values_only=True)]
            pages.append({"page": i, "text": f"Sheet: {sheet.title}\n" + "\n".join(rows)})
        return pages
    if ext in {".png", ".jpg", ".jpeg"}:
        try:
            import pytesseract
            from PIL import Image
            import io
            return [{"page": 1, "text": normalize(pytesseract.image_to_string(Image.open(io.BytesIO(content))))}]
        except Exception as exc:
            raise ValueError("Image OCR needs Tesseract installed on this machine.") from exc
    return [{"page": 1, "text": normalize(content.decode("utf-8-sig", errors="replace"))}]


def classify(text: str) -> tuple[str, float, str]:
    lower = text.lower()
    signals = {
        "Invoice": ["invoice", "bill to", "amount due", "subtotal", "payment terms"],
        "Contract": ["agreement", "whereas", "hereby", "effective date", "termination"],
        "Financial statement": ["balance sheet", "income statement", "cash flow", "assets", "liabilities"],
        "Purchase order": ["purchase order", "po number", "ship to", "quantity", "unit price"],
        "Insurance claim": ["claim number", "policy number", "claimant", "incident date", "coverage"],
        "Resume": ["experience", "education", "skills", "curriculum vitae", "work history"],
        "Research paper": ["abstract", "methodology", "references", "literature review", "results"],
        "Business report": ["executive summary", "key findings", "recommendations", "quarterly", "report"],
        "Legal document": ["court", "plaintiff", "defendant", "legal notice", "jurisdiction", "statute"],
        "Email": ["from:", "to:", "subject:", "dear ", "regards,"],
    }
    scores = {k: sum(1 for word in v if word in lower) for k, v in signals.items()}
    kind, score = max(scores.items(), key=lambda item: item[1])
    evidence = [w for w in signals[kind] if w in lower]
    if not score:
        return "Other", 0.5, "No clear document-type signals found."
    confidence = min(0.98, 0.62 + score * 0.075)
    return kind, round(confidence, 2), "Matched terms: " + ", ".join(evidence[:4])


def evidence(text: str, pattern: str) -> str | None:
    match = re.search(pattern, text, re.I | re.M)
    return match.group(0).strip() if match else None


def analyze(name: str, pages: list[dict[str, Any]], doc_id: str) -> dict[str, Any]:
    full = "\n".join(p["text"] for p in pages)
    kind, confidence, reason = classify(full)
    fields: dict[str, Any] = {}
    candidates = {
        "invoice_number": r"(?:invoice\s*(?:number|#|no\.?))\s*[:#-]?\s*[A-Z0-9-]+",
        "invoice_date": r"(?:invoice\s*date|date)\s*[:#-]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
        "total": r"(?:total\s*due|amount\s*due|grand\s*total|total)\s*[:$ ]+\$?\s*[\d,]+\.\d{2}",
        "email": r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}",
        "effective_date": r"(?:effective date|effective as of)\s*[:#-]?\s*[A-Za-z0-9, /-]+",
        "phone": r"(?:\+?\d[\d .()-]{7,}\d)",
    }
    for key, pattern in candidates.items():
        found = evidence(full, pattern)
        if found:
            page_num = next((p["page"] for p in pages if found in p["text"]), 1)
            fields[key] = {"value": found.split(":", 1)[-1].strip() if ":" in found else found, "confidence": 0.91, "verified": True, "source": {"page": page_num, "quote": found}}
    words = re.findall(r"\b[A-Za-z][\w'-]{3,}\b", full)
    sentence_list = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", full) if len(s.strip()) > 35]
    summary = " ".join(sentence_list[:3])[:620] if sentence_list else "No readable text was found in this document."
    findings = sentence_list[:4]
    review = confidence < 0.72 or len(full.strip()) < 40
    chunks = []
    for p in pages:
        for start in range(0, len(p["text"]), 1100):
            piece = p["text"][start:start + 1100].strip()
            if piece:
                chunks.append({"page": p["page"], "text": piece})
    summary_text = summary
    if os.getenv("OPENAI_API_KEY") and full.strip():
        generated = openai_completion([
            {"role": "system", "content": "Analyze this document and return JSON with document_type (one of invoice, contract, resume, financial_statement, purchase_order, insurance_claim, legal_document, research_paper, business_report, email, other), confidence (0 to 1), reasoning_summary, executive_summary, key_findings (array), and extracted_fields (array of objects with name, value, source_quote, page, confidence). Use only document evidence. Each extracted field must quote exact supporting text in source_quote; omit unsupported fields. Do not invent page numbers."},
            {"role": "user", "content": full[:18000]},
        ], json_mode=True)
        if generated:
            try:
                parsed = json.loads(generated)
                summary_text = str(parsed.get("executive_summary", summary))[:1000]
                if isinstance(parsed.get("key_findings"), list):
                    findings = [str(x)[:400] for x in parsed["key_findings"][:6]]
                known_types = {"invoice", "contract", "resume", "financial_statement", "purchase_order", "insurance_claim", "legal_document", "research_paper", "business_report", "email", "other"}
                llm_kind = str(parsed.get("document_type", "")).lower()
                if llm_kind in known_types:
                    kind = llm_kind
                    confidence = min(0.99, max(0.0, float(parsed.get("confidence", confidence))))
                    reason = str(parsed.get("reasoning_summary", reason))[:300]
                for field in parsed.get("extracted_fields", [])[:20]:
                    if not isinstance(field, dict):
                        continue
                    quote = str(field.get("source_quote", ""))[:300]
                    value = str(field.get("value", ""))[:300]
                    if not quote or not value or quote.casefold() not in full.casefold():
                        continue
                    found_page = next((p["page"] for p in pages if quote.casefold() in p["text"].casefold()), 1)
                    fields[str(field.get("name", "field"))[:80]] = {"value": value, "confidence": min(1.0, max(0.0, float(field.get("confidence", 0.75)))), "verified": True, "source": {"page": found_page, "quote": quote}}
            except (ValueError, TypeError):
                pass
    extracted = {"schema": "DocumentFields", "fields": fields, "valid": True}
    try:
        extracted = ExtractionEnvelope.model_validate(extracted).model_dump(by_alias=True)
    except Exception:
        review = True
    return {
        "document_id": doc_id, "document_type": kind.lower().replace(" ", "_"),
        "confidence": confidence, "reasoning_summary": reason, "requires_review": review,
        "extraction": extracted,
        "summary": {"executive_summary": summary_text, "key_findings": findings,
                    "important_dates": re.findall(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})\b", full, re.I)[:8]},
        "chunks": chunks,
        "stats": {"characters": len(full), "words": len(words), "pages": len(pages), "estimated_cost_usd": round(max(0.0001, len(full) / 4 * 0.00000015), 5)},
    }


def row_json(row: sqlite3.Row) -> dict[str, Any]:
    result = json.loads(row["result"])
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "status": row["status"],
            "confidence": row["confidence"], "created_at": row["created_at"], "latency_ms": row["latency_ms"],
            "bytes": row["bytes"], "review": bool(row["review"]), "result": result}


@app.get("/api/health")
def health():
    return {"status": "ok", "ai_provider": "openai" if os.getenv("OPENAI_API_KEY") else "local evidence-first", "ocr": "tesseract optional"}


@app.get("/api/documents")
def documents():
    with db() as conn:
        return [row_json(r) for r in conn.execute("SELECT * FROM documents ORDER BY created_at DESC")]


@app.post("/api/documents")
async def upload(file: UploadFile = File(...)):
    name = Path(file.filename or "document.txt").name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(415, "Supported formats: PDF, DOCX, XLSX, CSV, TXT, PNG, JPG.")
    raw = await file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Maximum file size is 25 MB.")
    digest = hashlib.sha256(raw).hexdigest()
    with db() as conn:
        prior = conn.execute("SELECT * FROM documents WHERE digest=?", (digest,)).fetchone()
        if prior:
            raise HTTPException(409, f"This file is already in your library ({prior['id']}).")
    start = time.perf_counter()
    try:
        pages = extract_file(name, raw)
        doc_id = str(uuid.uuid4())
        result = analyze(name, pages, doc_id)
    except Exception as exc:
        raise HTTPException(422, f"Could not process this document: {str(exc)}") from exc
    elapsed = round((time.perf_counter() - start) * 1000, 1)
    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        conn.execute("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (doc_id, name, result["document_type"], "Requires review" if result["requires_review"] else "Completed",
                      result["confidence"], "\n".join(p["text"] for p in pages), json.dumps(pages), json.dumps(result), digest, now, elapsed, len(raw), int(result["requires_review"])))
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    return row_json(row)


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: str):
    with db() as conn:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Document not found")
    data = row_json(row)
    data["text"] = row["text"]
    data["pages"] = json.loads(row["pages"])
    with db() as conn:
        data["reviews"] = [dict(r) for r in conn.execute("SELECT id, approved, corrected_extraction, comment, created_at FROM reviews WHERE document_id=? ORDER BY id", (doc_id,))]
    return data


@app.post("/api/documents/{doc_id}/review")
def review_document(doc_id: str, request: ReviewRequest):
    corrected = None
    if request.corrected_extraction is not None:
        try:
            corrected = ExtractionEnvelope.model_validate(request.corrected_extraction).model_dump(by_alias=True)
        except Exception as exc:
            raise HTTPException(422, f"Corrected extraction does not match the validated field schema: {exc}") from exc
    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        exists = conn.execute("SELECT id FROM documents WHERE id=?", (doc_id,)).fetchone()
        if not exists:
            raise HTTPException(404, "Document not found")
        conn.execute("INSERT INTO reviews (document_id, approved, corrected_extraction, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                     (doc_id, int(request.approved), json.dumps(corrected) if corrected else None, request.comment, now))
        conn.execute("UPDATE documents SET status=?, review=0 WHERE id=?", ("Completed" if request.approved else "Rejected", doc_id))
    return {"saved": True, "status": "Completed" if request.approved else "Rejected", "created_at": now}


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: str):
    with db() as conn:
        cursor = conn.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    if not cursor.rowcount:
        raise HTTPException(404, "Document not found")
    return {"deleted": True}


@app.post("/api/ask")
def ask(request: AskRequest):
    terms = {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", request.question)}
    with db() as conn:
        rows = conn.execute("SELECT * FROM documents").fetchall()
    if request.document_ids:
        rows = [r for r in rows if r["id"] in request.document_ids]
    ranked = []
    for row in rows:
        result = json.loads(row["result"])
        for chunk in result["chunks"]:
            words = set(re.findall(r"[A-Za-z0-9]{3,}", chunk["text"].lower()))
            overlap = len(terms & words) / max(1, len(terms))
            if overlap:
                ranked.append((overlap, row, chunk))
    ranked.sort(key=lambda x: x[0], reverse=True)
    sources = [{"document_id": row["id"], "document": row["name"], "page": chunk["page"], "quote": chunk["text"][:520], "relevance": round(score, 2)} for score, row, chunk in ranked[:4]]
    if not sources or sources[0]["relevance"] < 0.12:
        return {"answer": "I couldn’t find enough evidence in the selected documents to answer that. Try a more specific question or upload a relevant file.", "grounded": False, "sources": []}
    excerpts = " ".join(s["quote"] for s in sources[:2])
    answer = f"The documents contain the following relevant evidence: {excerpts[:1100]}"
    generated = openai_completion([
        {"role": "system", "content": "Answer the question using only the supplied document excerpts. If they do not support an answer, say the evidence is insufficient. Keep the answer concise and do not invent details."},
        {"role": "user", "content": f"Question: {request.question}\n\nEvidence:\n" + "\n\n".join(s["quote"] for s in sources)},
    ])
    if generated:
        answer = generated.strip()
    return {"answer": answer, "grounded": True, "sources": sources, "provider": "openai" if os.getenv("OPENAI_API_KEY") else "local retrieval"}


@app.get("/api/metrics")
def metrics():
    with db() as conn:
        rows = conn.execute("SELECT kind,status,confidence,latency_ms,result FROM documents").fetchall()
    kinds: dict[str, int] = {}
    costs = 0.0
    latencies = []
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
        costs += json.loads(r["result"])["stats"]["estimated_cost_usd"]
        latencies.append(r["latency_ms"])
    return {"documents_processed": len(rows), "awaiting_review": sum(r["status"] == "Requires review" for r in rows),
            "avg_confidence": round(sum(r["confidence"] for r in rows) / len(rows) * 100) if rows else None,
            "avg_latency_ms": round(sum(latencies) / len(latencies)) if rows else None,
            "estimated_cost_usd": round(costs, 4), "classification_distribution": kinds,
            "note": "Confidence is a model/rule score, not measured accuracy. Cost is a local estimate, not a provider invoice."}


@app.get("/api/evaluation")
def evaluation():
    # Small, explicit labeled fixture set; report only measured results on these examples.
    samples = [("Invoice #19 Amount Due $450.00", "invoice"), ("Employment agreement effective date", "contract"),
               ("Balance sheet assets liabilities", "financial_statement"), ("Candidate education and skills resume", "resume"),
               ("Quarterly executive summary report findings", "business_report"), ("Ship to purchase order quantity", "purchase_order"),
               ("Insurance claim policy number coverage", "insurance_claim"), ("Abstract methodology references results", "research_paper")]
    correct = sum(analyze("fixture.txt", [{"page": 1, "text": t}], "fixture")["document_type"] == label for t, label in samples)
    return {"benchmark_size": len(samples), "classification_accuracy": round(correct / len(samples) * 100, 1),
            "correct": correct, "label": "Measured on the built-in labeled fixture set", "fixtures": len(samples)}


app.mount("/", StaticFiles(directory="web", html=True), name="web")
