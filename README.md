# DocuMind AI

DocuMind AI is a local-first document intelligence workspace. Upload files, inspect parsed text and page references, review classification and extracted fields, summarize a file, search the library with grounded questions, and track runtime and evaluation signals.

## Run locally

Requires Python 3.10 or newer. OCR for image files and scanned PDFs also requires the Tesseract command line tool.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload --env-file .env
```

Copy `.env.example` to `.env` before starting. The app runs at [http://127.0.0.1:8000](http://127.0.0.1:8000). If you do not have a model key, use `uvicorn app:app --reload` and the local evidence-first pipeline still works.

Set `OPENAI_API_KEY` in `.env` to enable model-generated summaries, classification, and grounded answer phrasing. The API key stays on the server. Model-extracted fields are retained only when their supporting quote can be found in the document text. The local rules-based classifier and retrieval path work without a provider key.

## Workflow

1. Upload PDF, DOCX, XLSX, CSV, TXT, PNG, or JPEG files (up to 25 MB each).
2. Parse text and preserve page or worksheet references. Image-only PDFs and images use Tesseract when installed.
3. Classify the document and show matched evidence and a confidence score.
4. Capture supported fields into a Pydantic-validated JSON envelope with source quote, page, and confidence.
5. Generate a concise summary and key findings.
6. Ask questions across selected documents. The retrieval answer includes document and page citations, and reports when evidence is insufficient.
7. Review uncertain files, correct the structured output, and retain human corrections in a separate audit record; inspect timing, cost estimates, and a labeled classification fixture score.

Documents and processing results are stored in `./data/documind.sqlite3` on the local machine. Human review records are stored separately from the original AI analysis. Delete a document from the library to remove its document record. There is no user authentication in this portfolio build; keep it on a trusted machine.

## Evaluation and metrics

The evaluation screen reports classification accuracy measured against a small built-in labeled fixture set. Runtime confidence is displayed separately and is not presented as accuracy. Processing time is measured per file. Cost is explicitly an estimate based on extracted text size, not a provider invoice. Extraction accuracy, retrieval precision/recall, and human-rated faithfulness are not claimed as measured yet.

## API

- `GET /api/health` — service and provider status
- `GET /api/documents` — document library
- `POST /api/documents` — process one multipart file
- `GET /api/documents/{id}` — parsed text, pages, and analysis
- `DELETE /api/documents/{id}` — remove a document record
- `POST /api/ask` — retrieve evidence and answer a question
- `GET /api/metrics` — library-level operational metrics
- `GET /api/evaluation` — labeled classifier fixture score

The interactive dashboard is served by FastAPI at `/`.
