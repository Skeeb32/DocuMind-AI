<div align="center">

# DocuMind AI

### Turn document files into searchable, reviewable evidence.

Upload PDFs, office files, spreadsheets, or scans. DocuMind extracts their text, classifies them, captures supported fields, and lets you ask questions with source pages attached.

[![Stars](https://img.shields.io/github/stars/Skeeb32/DocuMind-AI?style=for-the-badge&logo=github&label=stars)](https://github.com/Skeeb32/DocuMind-AI/stargazers)
[![Forks](https://img.shields.io/github/forks/Skeeb32/DocuMind-AI?style=for-the-badge&logo=github&label=forks)](https://github.com/Skeeb32/DocuMind-AI/network/members)
[![Last commit](https://img.shields.io/github/last-commit/Skeeb32/DocuMind-AI?style=for-the-badge&logo=git&label=updated)](https://github.com/Skeeb32/DocuMind-AI/commits/main)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)

[Run locally](#-quick-start) · [Explore the workflow](#-how-it-works) · [API reference](#-api-reference) · [Contribute](#-contributing)

</div>

---

## The problem

Important details are trapped in PDFs, scans, invoices, reports, and spreadsheets. Finding one answer can mean opening files one by one, copying text, and hoping the summary did not lose the source.

DocuMind is a portfolio project that demonstrates a practical document workflow in one small application. It keeps a local document library, shows extracted evidence, flags uncertain results for review, and returns source pages alongside answers.

> **Designed for inspection.** A confidence score is shown as a score. Classification accuracy is calculated separately from a labeled fixture set. Estimated processing cost is labeled as an estimate.

## ✨ What you can do

| Capability | What it does |
| --- | --- |
| **Ingest common documents** | Upload PDF, DOCX, XLSX, CSV, TXT, PNG, and JPEG files, up to 25 MB each. SHA-256 hashes identify duplicate uploads. |
| **Extract text and page context** | Parse PDF pages, Word paragraphs and tables, and workbook sheets. Tesseract can OCR scanned PDFs and images when installed. |
| **Classify and extract** | Assign a document category, show the matched evidence, and validate extracted fields in a Pydantic envelope with source quotes and page numbers. |
| **Summarize** | Produce an executive summary, key findings, and dates found in the document. An OpenAI key enables generated summaries and analysis. |
| **Ask questions with sources** | Search the selected library with lexical term overlap and return relevant excerpts with document and page citations. OpenAI can phrase an answer using those excerpts. |
| **Review uncertain results** | Edit structured extraction, validate the correction, and store a separate human review record beside the original AI result. |
| **Inspect the pipeline** | View processing time, confidence, estimated cost, a document type breakdown, and fixture based classification accuracy. |

## 🖥️ Interface

The dashboard groups the work into an overview, document library, AI workspace, and evaluation view. The navigation uses a light translucent material treatment, while the document and metric panels stay opaque for readability.

The app runs locally at `http://127.0.0.1:8000`. Start it using the [Quick Start](#-quick-start) instructions to explore the current interface.

## 🔄 How it works

```mermaid
flowchart LR
    A[Upload a file] --> B{Format}
    B -->|PDF| C[Extract page text]
    B -->|DOCX| D[Read paragraphs and tables]
    B -->|XLSX or CSV| E[Read sheet or rows]
    B -->|TXT| F[Decode text]
    B -->|Image or scanned PDF| G[Optional Tesseract OCR]
    C --> H[Classify and analyze]
    D --> H
    E --> H
    F --> H
    G --> H
    H --> I[Pydantic validated fields]
    H --> J[Summary and search chunks]
    I --> K[SQLite document library]
    J --> K
    K --> L[Grounded question answering]
    K --> M[Human review and evaluation]
```

### Architecture

| Layer | Implementation |
| --- | --- |
| Web interface | Plain HTML, CSS, and JavaScript served by FastAPI |
| HTTP API | FastAPI with Pydantic request and extraction models |
| Document parsing | PyMuPDF, python-docx, openpyxl, Python CSV and text decoding |
| OCR | Optional Tesseract through pytesseract and Pillow |
| Persistence | SQLite database in `data/documind.sqlite3` |
| Classification | Transparent keyword scoring locally, optional OpenAI Chat Completions analysis |
| Search | Local lexical overlap over text chunks with page metadata |
| Model generated text | Optional OpenAI API, configured on the server |

The current search is lexical. The app does not include a vector database, embedding model, background job queue, authentication, or deployment pipeline.

## 🚀 Quick start

### Prerequisites

- Python 3.10 or newer
- Tesseract OCR if you want to process image files or scanned, image only PDFs
- An OpenAI API key only if you want model generated summaries, classification, and answer phrasing

### 1. Clone the repository

```bash
git clone https://github.com/Skeeb32/DocuMind-AI.git
cd DocuMind-AI
```

### 2. Create an environment and install packages

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

On Windows PowerShell, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

### 3. Configure optional model access

Copy `.env.example` to `.env`, then add a key if you want to enable the OpenAI integration:

```dotenv
OPENAI_API_KEY=your-key-here
OPENAI_MODEL=gpt-4o-mini
DATA_DIR=./data
```

Keep `.env` private. The example configuration contains no credentials. Without a key, the local parsing, keyword classification, regex based extraction, summary fallback, and lexical search remain available.

### 4. Start the application

With `.env` configured:

```bash
uvicorn app:app --reload --env-file .env
```

Without a `.env` file:

```bash
uvicorn app:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Use **Upload documents** or choose **Load a sample workspace** to see the dashboard with example files.

## 💬 Usage

1. Upload one or more supported files from the Overview or Documents page.
2. Open a document to inspect the classification reasoning, extracted text, structured fields, summary, and processing details.
3. Open **AI workspace**, choose the documents in scope, and ask a question. Answers show matching excerpts and their source pages.
4. Open a document marked **Requires review** to edit the extraction JSON and save a validated reviewer correction.
5. Visit **Evaluation** to inspect measured classification results and local runtime signals.

### Try the API

FastAPI serves interactive API documentation at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) while the application is running.

Upload a file from a terminal:

```bash
curl -X POST http://127.0.0.1:8000/api/documents \
  -F "file=@./sample-invoice.pdf"
```

Ask a question across all documents:

```bash
curl -X POST http://127.0.0.1:8000/api/ask \
  -H "Content-Type: application/json" \
  -d '{"question":"What is the invoice total?","document_ids":[]}'
```

Useful endpoints:

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Service and provider status |
| `GET` | `/api/documents` | List processed documents |
| `POST` | `/api/documents` | Upload and process a file |
| `GET` | `/api/documents/{id}` | Get analysis, pages, and review records |
| `POST` | `/api/documents/{id}/review` | Save reviewer approval and validated correction |
| `DELETE` | `/api/documents/{id}` | Delete a document record |
| `POST` | `/api/ask` | Search documents and answer from retrieved evidence |
| `GET` | `/api/metrics` | Aggregate local workspace metrics |
| `GET` | `/api/evaluation` | Score the built in classification fixtures |

## 📈 Metrics and evaluation

The Evaluation view reports the live result from a small labeled classification fixture set. This is a fixture score, not a claim about classification quality on arbitrary documents. The interface keeps confidence separate from accuracy.

Processing time is measured locally for each upload. Cost is estimated from extracted text size and is not a provider invoice. The project does not currently measure extraction accuracy, retrieval precision or recall, answer faithfulness, or production reliability.

The repository currently has no automated test suite, release, CI workflow, or published coverage report. These indicators are intentionally omitted from the badges above.

## 🛠️ Development

Run the application with reload enabled:

```bash
uvicorn app:app --reload
```

Check Python syntax:

```bash
python -m compileall -q app.py
```

There are no automated tests yet. Contributions that add tests should cover file format parsing, validation, review recording, duplicate handling, and retrieval citations.

### Data and configuration

- Uploaded document content and analysis are stored in SQLite under `DATA_DIR`.
- `OPENAI_API_KEY` is read server side and is never included in browser code.
- `OPENAI_MODEL` selects the configured Chat Completions model. The default is `gpt-4o-mini`.
- `DATA_DIR` controls the database location and defaults to `./data`.
- Individual uploads are limited to 25 MB.

## 🧭 Roadmap

This roadmap describes potential next steps, not shipped functionality.

- [ ] Add automated tests for ingestion, extraction, review, and retrieval
- [ ] Add embeddings and vector search with metadata filtering
- [ ] Move long running ingestion to a durable background worker
- [ ] Add document comparison and reusable custom extraction schemas
- [ ] Track field level extraction accuracy and retrieval quality against labeled data
- [ ] Add authentication and deployment guidance for a hosted environment

## 🤝 Contributing

Issues and pull requests are welcome. Please keep changes focused and describe the behavior you changed.

1. Fork the project and create a branch from `main`.
2. Set up the local environment using [Quick Start](#-quick-start).
3. Make a focused change and include tests when practical.
4. Run `python -m compileall -q app.py` and any tests you add.
5. Open a pull request with a clear summary, steps to verify, and screenshots for interface changes.

For larger changes, open an issue first so implementation scope can be discussed. Please do not commit `.env`, local database files, or private documents.

## For engineers and recruiters

DocuMind demonstrates a full document processing path from upload through parsing, classification, structured output, review, search, and evaluation. It combines Python API design, file format handling, schema validation, persistent storage, browser interface work, and evidence linked responses.

The most instructive engineering decisions are visible in the code:

- Optional model access with a functional local fallback
- Extracted values carry supporting quotes and page references where detected
- Human corrections are recorded separately from the original analysis
- Duplicate uploads are detected by content hash
- Evaluation distinguishes labeled fixture accuracy from runtime confidence

## ⭐ Support the project

If DocuMind helps you learn about document intelligence, star the repository, try it locally, open an issue, or send a focused pull request.

<div align="center">

**[⭐ Star](https://github.com/Skeeb32/DocuMind-AI/stargazers) · [🍴 Fork](https://github.com/Skeeb32/DocuMind-AI/fork) · [🐛 Open an issue](https://github.com/Skeeb32/DocuMind-AI/issues/new)**

</div>
