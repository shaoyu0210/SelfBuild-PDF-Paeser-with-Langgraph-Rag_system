# PDF RAG System

A PDF parsing and Retrieval-Augmented Generation (RAG) service. Built around a **FastAPI** backend that exposes
async PDF parsers backed by **Google Gemini**, **Google Cloud Storage**, and **Pinecone**, with a side **LangGraph**
agent that demonstrates a supervisor → parse → embed → RAG workflow.

The system handles three PDF flavours with different parsers:

| Parser | Layout | Engine |
|---|---|---|
| `TablePDFParser` | Standard horizontal text + tables | `pdfplumber` (text + table-to-Markdown) with `pytesseract` OCR fallback |
| `VerticalPDFParser` | Vertical / mixed layouts (e.g. Japanese) | `pdfminer.six` blocks → Gemini reorder → Markdown |
| `VerticalPDFGeminiOCRParser` | Image-heavy / hand-scanned | Page rendered to image → Gemini multimodal OCR |

All parsers emit the same `PDFParseResult` schema, upload extracted images to GCS asynchronously, and optionally use
Gemini to summarise images and prune meaningless icons.

---

## ✨ Features

- **FastAPI service** (`app/api/server.py`) with auto-generated Swagger / ReDoc docs and Cloud Run-ready `Dockerfile`.
- **Three async parsers** that share one Pydantic output schema (`PDFParseResult`).
- **Page-level router** (`app/services/router/route.py`) decides per page whether to OCR or to use layout extraction.
- **GCS integration** — extracted images are uploaded in parallel via `asyncio.to_thread`.
- **Optional Gemini image summarisation** — when a `query` is supplied, each image gets a summary; images judged "meaningless" are deleted from GCS.
- **LangGraph agent demo** (`app/langgraph_demo.py`) — supervisor agent that routes between parsing, vectorising into Pinecone, and answering RAG questions, with a Streamlit UI.
- **CLI** (`app/main.py`) for running parsers from the terminal without spinning up the server.

---

## 🏗 Architecture

See [`loderpipeline.drawio`](./loderpipeline.drawio) (open with [draw.io / diagrams.net](https://app.diagrams.net/)) for the full per-page pipeline.

```
                         ┌──────────────┐
                         │  Input PDF   │
                         └──────┬───────┘
                                │  per page (asyncio.gather)
              ┌─────────────────┴─────────────────┐
              ▼                                   ▼
     ┌────────────────┐                  ┌─────────────────┐
     │  Text path     │                  │  Image path     │
     │                │                  │                 │
     │ router.is_image│                  │ IMGLoader       │
     │ _pdf?          │                  │ (PyMuPDF/fitz)  │
     │   ├ true →OCR  │                  │   │             │
     │   └ false→Layout                  │   ▼             │
     │     (table/    │                  │ GCS upload      │
     │      vertical) │                  │ (async public)  │
     └───────┬────────┘                  └────────┬────────┘
             │                                    │
             └─────────────────┬──────────────────┘
                               ▼
                       PageData per page
                               │
                               ▼  (optional, if `query` is given)
                       LLMWorkers (Gemini)
                       • image summary
                       • drop meaningless icons (and delete from GCS)
                               │
                               ▼
                       PDFParseResult
```

---

## 🚀 Quick Start (FastAPI — primary path)

### 1. Install

```bash
# Recommended: uv
uv sync

# Or pip
pip install -e .
```

System dependencies for OCR / `pdf2image`:

```bash
# macOS
brew install tesseract tesseract-lang poppler

# Debian / Ubuntu
sudo apt-get install tesseract-ocr tesseract-ocr-chi-tra poppler-utils
```

### 2. Configure

```bash
cp .env.example .env
# fill in: GOOGLE_API_KEY, PROJECT_ID, SERVICE_ACCOUNT_KEY_PATH,
#         PINECONE_API_KEY, AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT_EMBEDDINGS
```

### 3. Run

```bash
uvicorn app.api.server:app --reload
# or:  python -m app.api.start_server
# or via the entry point installed by pyproject.toml:
pdf-rag-api
```

Then open `http://localhost:8000/docs`.

### 4. Try it

```bash
curl http://localhost:8000/health

curl -X POST http://localhost:8000/api/v1/parse \
  -F "file=@./your.pdf" \
  -F "parser_type=table" \
  -F "pdf_name=your_pdf" \
  -F "query=去除無意義的icon"
```

Or use the Python client:

```bash
python examples/api_client.py --pdf ./your.pdf --type table --name your_pdf
```

### API endpoints

| Method | Path | Notes |
|---|---|---|
| GET  | `/`                              | health |
| GET  | `/health`                        | health |
| POST | `/api/v1/parse`                  | `parser_type ∈ {table, vertical, vertical-gemini-ocr}` |
| POST | `/api/v1/parse/table`            | shortcut for `TablePDFParser` |
| POST | `/api/v1/parse/vertical`         | shortcut for `VerticalPDFParser` |
| POST | `/api/v1/parse/vertical-gemini-ocr` | shortcut for `VerticalPDFGeminiOCRParser` |

All `/parse*` endpoints accept multipart form fields: `file` (PDF), `pdf_name` (str), `query` (str, optional), `output_path` (str, optional — server-side save).

---

## 🐳 Docker / Cloud Run

```bash
docker build -t pdf-rag-system .
docker run -p 8000:8000 --env-file .env pdf-rag-system
```

Cloud Run (uses `$PORT` automatically):

```bash
gcloud run deploy pdf-rag-system \
  --source . \
  --region asia-east1 \
  --allow-unauthenticated \
  --set-env-vars "PROJECT_ID=${PROJECT_ID}" \
  --set-secrets "GOOGLE_API_KEY=google-api-key:latest"
```

---

## 🧠 LangGraph Agent (bonus track)

`app/langgraph_demo.py` shows an agentic workflow built on **LangGraph** with a Streamlit UI. The supervisor routes
each user turn between three workers:

```
            ┌──────────────┐
            │  supervisor  │
            └──┬────────┬──┘
               │        │
        parse  │        │  rag
               ▼        ▼
         ┌────────┐  ┌──────────────────────┐
         │ parse  │  │ rag (load_vector +   │
         │ node   │  │ vector_search agent) │
         └───┬────┘  └──────────┬───────────┘
             ▼                  ▼
         summary             answer
         agent
```

State flags `parse` / `embed` decide whether to skip steps (already-parsed docs go straight to retrieval).

```bash
streamlit run app/langgraph_demo.py
```

---

## 💬 Other entry points

```bash
# Standalone chat UI on top of the RAG layer (after vectors are loaded)
streamlit run app/streamlit_chat.py

# Streamlit viewer for a parsed JSON result (uses ./text.json by default)
streamlit run output_viewer/st_viewer.py

# CLI parser (no server)
python -m app.main --type table --pdf ./your.pdf --name your_pdf --query "去除無意義的icon"
```

---

## 📁 Project structure

```
pdf-rag-system/
├── app/
│   ├── api/                       # FastAPI service
│   │   ├── server.py
│   │   └── start_server.py
│   ├── services/
│   │   ├── loader/                # text / image extraction
│   │   │   ├── img_loader.py            # PyMuPDF + GCS upload
│   │   │   ├── ocr_loader.py            # pdf2image + pytesseract
│   │   │   ├── ocr_vertical_loader.py   # Gemini multimodal OCR
│   │   │   ├── table_text_loader.py     # pdfplumber + tables→Markdown
│   │   │   └── vertical_text_loader.py  # pdfminer + Gemini reorder
│   │   ├── llm/gemini.py          # LLMWorkers: image summary + filter
│   │   ├── gcs/gcs_func.py        # GCS upload / download / delete
│   │   ├── prompt/system_prompt.py
│   │   ├── router/route.py        # is_image_pdf decision
│   │   ├── rag_system/            # Pinecone + RAG chain
│   │   ├── table_pdf_parser.py
│   │   ├── vertical_pdf_parser.py
│   │   └── vertical_pdf_gemini_ocr_parser.py
│   ├── llm/gemini.py              # LangChain wrapper around Gemini
│   ├── schema/output_schema.py    # Pydantic PDFParseResult / PageData
│   ├── langgraph_demo.py          # supervisor agent + Streamlit UI
│   ├── streamlit_chat.py          # chat-only UI
│   └── main.py                    # CLI
├── examples/api_client.py         # Python client demo
├── output_viewer/st_viewer.py     # Streamlit viewer for parsed JSON
├── loderpipeline.drawio           # architecture diagram
├── Dockerfile
├── pyproject.toml
├── .env.example
└── README.md
```

---

## 🛠 Tech stack

- **Web**: FastAPI + Uvicorn
- **PDF**: PyMuPDF (`fitz`), pdfplumber, pdfminer.six, pdf2image
- **OCR**: pytesseract (`eng+chi_tra`), Gemini multimodal OCR
- **LLM**: Google Gemini (`gemini-2.5-flash`, `gemini-2.5-pro`) via `langchain-google-genai` and `google-genai`
- **RAG**: LangChain + LangGraph, Pinecone, Azure OpenAI embeddings
- **Cloud**: Google Cloud Storage, Cloud Run-ready container
- **Validation**: Pydantic
- **UI** (demos): Streamlit

---

## 📊 Demos

**Parser**
![parser demo](./parser%20demo.gif)

**Gemini image summarisation**
![Gemini summary](./Gemini_summary.gif)

**LangGraph supervisor + RAG**
![langgraph demo](./langgraph%20demo%20gif.gif)

**Table extraction** — input table in PDF (Table 4) → Markdown:

![Table 4](./Table4.png)
![extraction](./table_demo.gif)
![result](./result.png)

**Vertical PDF parsing** — `VerticalPDFParser` handles traditional Chinese vertical layouts
(right-to-left, top-to-bottom). Each screenshot below is a side-by-side view from
`output_viewer/st_viewer.py`: **left** = the reordered text the parser emits, **right** = the
original PDF page. Mixed body text + inline images are kept aligned per page.

![vertical demo 1](./vertical_demo_result1.png)
![vertical demo 2](./vertical_demo_result2.png)
![vertical demo 3](./vertical_demo_result3.png)
