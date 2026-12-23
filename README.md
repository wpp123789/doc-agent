# Doc Agent

A document Q&A agent, built as a portfolio project.

- **Backend:** a [Google ADK](https://adk.dev) agent (Python 3.12), served over the
  [AG-UI](https://docs.ag-ui.com) protocol with FastAPI.
- **Frontend:** a Next.js (App Router, TypeScript, Tailwind) chat UI built with
  [CopilotKit](https://docs.copilotkit.ai).

- **RAG:** PDFs are split with LangChain, embedded with `gemini-embedding-001` (768
  dimensions) and stored in Supabase Postgres with pgvector.

The agent has two tools: `search_documents(query)`, which finds relevant passages in the
uploaded PDFs, and `get_current_time(city)`, a small demo tool.

Built by following the official guide: https://adk.dev/integrations/copilotkit/

## Folder structure

```
doc-agent/
├── backend/
│   ├── agent.py            # ADK agent + FastAPI app with the /ag-ui and /upload endpoints
│   ├── rag.py              # PDF ingestion and the search_documents tool
│   ├── ingest.py           # command line: ingest one PDF
│   ├── sql/001_documents.sql  # table, HNSW index and search function
│   ├── requirements.txt    # pinned Python dependencies
│   └── .env.example        # template for the Gemini and Supabase keys
├── frontend/
│   ├── app/
│   │   ├── api/copilotkit/[[...slug]]/route.ts  # CopilotKit runtime → backend
│   │   ├── providers.tsx   # <CopilotKit> provider
│   │   ├── layout.tsx      # root layout, wraps the app in Providers
│   │   ├── page.tsx        # upload bar + full-height CopilotChat
│   │   ├── upload-button.tsx  # "Upload PDF" button
│   │   └── globals.css     # Tailwind
│   ├── package.json
│   └── .env.example        # template for the backend URLs
├── docs/                   # put PDFs to ingest here
└── eval/                   # evaluation (empty for now)
```

## Prerequisites

- Python 3.12 (with [uv](https://docs.astral.sh/uv/), or plain `python3.12`)
- Node.js 20 or later
- A Gemini API key from https://aistudio.google.com/apikey
- A [Supabase](https://supabase.com) project

## Set up the database (once)

1. In the Supabase dashboard, open **SQL Editor**, paste `backend/sql/001_documents.sql`
   and run it.
2. Copy the project URL and the `service_role` key from the project's API settings. They go
   in `backend/.env` in the next step. The service role key bypasses all access rules, so
   never put it in the frontend.

## Run the backend

```bash
cd backend
uv venv --python 3.12 .venv          # or: python3.12 -m venv .venv
source .venv/bin/activate
uv pip install -r requirements.txt   # or: pip install -r requirements.txt
cp .env.example .env                 # then put your real keys in .env
uvicorn agent:app --reload --port 8000
```

The AG-UI endpoint is now at `http://localhost:8000/ag-ui`, and PDF upload is at
`POST http://localhost:8000/upload`.

## Add a document

Use the **Upload PDF** button in the UI, or the command line:

```bash
cd backend
source .venv/bin/activate
python ingest.py ../docs/<file>.pdf
```

Ingesting a file with the same name again replaces its old chunks. Scanned PDFs without a
text layer are not supported.

## Run the frontend

In a second terminal:

```bash
cd frontend
npm install
cp .env.example .env.local           # optional: the defaults already point to localhost:8000
npm run dev
```

Open http://localhost:3000 and upload a PDF and ask a question about it. Answers cite
their source like `[file.pdf, p. 12]`. *"What time is it in Tokyo?"* tests the other tool.
