# Doc Agent

A document Q&A agent, built as a portfolio project.

- **Backend:** a [Google ADK](https://adk.dev) agent (Python 3.12), served over the
  [AG-UI](https://docs.ag-ui.com) protocol with FastAPI.
- **Frontend:** a Next.js (App Router, TypeScript, Tailwind) chat UI built with
  [CopilotKit](https://docs.copilotkit.ai).

This is the skeleton stage: the agent has a single demo tool, `get_current_time(city)`.
Document retrieval (RAG) comes later.

Built by following the official guide: https://adk.dev/integrations/copilotkit/

## Folder structure

```
doc-agent/
├── backend/
│   ├── agent.py            # ADK agent + tool + FastAPI app with the /ag-ui endpoint
│   ├── requirements.txt    # pinned Python dependencies
│   └── .env.example        # template for GOOGLE_API_KEY
├── frontend/
│   ├── app/
│   │   ├── api/copilotkit/[[...slug]]/route.ts  # CopilotKit runtime → backend
│   │   ├── providers.tsx   # <CopilotKit> provider
│   │   ├── layout.tsx      # root layout, wraps the app in Providers
│   │   ├── page.tsx        # full-height CopilotChat
│   │   └── globals.css     # Tailwind
│   ├── package.json
│   └── .env.example        # template for ADK_AG_UI_URL
├── docs/                   # project notes (empty for now)
└── eval/                   # evaluation (empty for now)
```

## Prerequisites

- Python 3.12 (with [uv](https://docs.astral.sh/uv/), or plain `python3.12`)
- Node.js 20 or later
- A Gemini API key from https://aistudio.google.com/apikey

## Run the backend

```bash
cd backend
uv venv --python 3.12 .venv          # or: python3.12 -m venv .venv
source .venv/bin/activate
uv pip install -r requirements.txt   # or: pip install -r requirements.txt
cp .env.example .env                 # then put your real key in .env
uvicorn agent:app --reload --port 8000
```

The AG-UI endpoint is now at `http://localhost:8000/ag-ui`.

## Run the frontend

In a second terminal:

```bash
cd frontend
npm install
cp .env.example .env.local           # optional: the default already points to localhost:8000
npm run dev
```

Open http://localhost:3000 and ask: *"What time is it in Tokyo?"*
