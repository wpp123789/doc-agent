# Doc Agent

A document Q&A agent, built as a portfolio project.

- **Backend:** a [Google ADK](https://adk.dev) agent (Python 3.12), served over the
  [AG-UI](https://docs.ag-ui.com) protocol with FastAPI.
- **Frontend:** a Next.js (App Router, TypeScript, Tailwind) chat UI built with
  [CopilotKit](https://docs.copilotkit.ai).

- **RAG:** PDFs are split with LangChain, embedded with `gemini-embedding-001` (768
  dimensions) and stored in Supabase Postgres with pgvector.

- **Web search:** our own [MCP](https://modelcontextprotocol.io) server, which calls the
  [Tavily](https://tavily.com) Search API.

- **Verification:** every answer is checked against its sources before it is shown. See
  [Answer verification](#answer-verification).

The agent has three tools:

| Tool | What it does | How it is connected |
| --- | --- | --- |
| `search_documents(query)` | finds relevant passages in the uploaded PDFs | Python function |
| `web_search(query, max_results)` | searches the web for recent or missing facts | MCP server, over stdio |
| `get_current_time(city)` | small demo tool | Python function |

Built by following the official guide: https://adk.dev/integrations/copilotkit/

## Folder structure

```
doc-agent/
├── backend/
│   ├── agent.py            # ADK agent + FastAPI app with the /ag-ui and /upload endpoints
│   ├── models.py           # Gemini with retries and a fallback model
│   ├── verified_agent.py   # ADK agent that verifies, shows its status, limits the time
│   ├── verification.py     # claim check (LLM judge), guard, policy and log
│   ├── citations.py        # evidence and citation check (plain code)
│   ├── tests/              # offline tests, no API keys needed
│   ├── rag.py              # PDF ingestion and the search_documents tool
│   ├── ingest.py           # command line: ingest one PDF
│   ├── mcp_server/web_search_server.py  # MCP server with the web_search tool
│   ├── sql/001_documents.sql  # table, HNSW index and search function
│   ├── requirements.txt    # pinned Python dependencies
│   └── .env.example        # template for the Gemini, Supabase and Tavily keys
├── frontend/
│   ├── app/
│   │   ├── api/copilotkit/[[...slug]]/route.ts  # CopilotKit runtime → backend
│   │   ├── providers.tsx   # <CopilotKit> provider
│   │   ├── layout.tsx      # root layout, wraps the app in Providers
│   │   ├── page.tsx        # upload bar + full-height CopilotChat
│   │   ├── agent-status.tsx  # "Searching..." status and "Verified: 4/4 claims" badge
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
- A Tavily API key from https://app.tavily.com (only needed for web search)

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

You don't start the MCP server yourself: the agent runs it as a subprocess the first time
it is needed, and stops it when the backend shuts down.

## Answer verification

1. **Citation check** (code): every `[file.pdf, p. N]` and `[title](url)` must match a source
   that a tool returned for this question. A title without a url is turned into a link.
2. **Claim check** (one LLM call): splits the draft into claims and labels each one
   `supported`, `partially_supported` or `not_supported`, with evidence ids.
3. **Guard** (code): looks for claims whose numbers or names (`28.4`, `GPT-3`) are not in the
   evidence they cite. Names with a number are also checked in the draft sentence. By default it
   only logs what it finds and never changes the answer, because it removed more correct claims than
   wrong ones in the [baseline evaluation](backend/eval/BASELINE.md). With `GUARD_MODE=enforce`,
   such a claim becomes `not_supported`, whatever the LLM said; if the name is only an example in
   parentheses, just the parentheses are removed.
4. **Policy** (code): return the answer, remove what isn't supported, or abstain.

The draft never reaches the browser: the chat shows a status until the final answer is ready.
Each result is one JSON line in `backend/logs/verification.jsonl`. Set `VERIFY_ANSWERS=false` in
`backend/.env` and restart the backend to turn verification off. `GUARD_MODE` (`log` or `enforce`)
is set in the same file.

A question takes at most 55 seconds (`TURN_TIMEOUT_SECONDS`), then the user gets a "busy" message.

Run the offline tests from `backend/`:

```bash
python -m unittest discover tests
```

## Test the MCP server on its own

The [MCP Inspector](https://github.com/modelcontextprotocol/inspector) is a small client for
trying out MCP servers. From `backend/`, with the virtual environment active:

```bash
npx @modelcontextprotocol/inspector python mcp_server/web_search_server.py
```

In the page it opens, click **Connect**, then **Tools** → **List Tools** → `web_search`,
enter a query and run it. The same from the command line:

```bash
# list the tools (no Tavily key needed)
npx @modelcontextprotocol/inspector --cli python mcp_server/web_search_server.py \
  --method tools/list

# call web_search (uses one Tavily credit)
npx @modelcontextprotocol/inspector --cli python mcp_server/web_search_server.py \
  --method tools/call --tool-name web_search --tool-arg query="latest Python release"

# see the missing-key error, whatever is in .env
npx @modelcontextprotocol/inspector --cli env TAVILY_API_KEY= python mcp_server/web_search_server.py \
  --method tools/call --tool-name web_search --tool-arg query="test"
```

## Test the agent with adk web

ADK's developer UI shows every tool call with its arguments and result:

```bash
cd backend
source .venv/bin/activate
adk web . --port 8001                # then open http://localhost:8001
```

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
their source like `[file.pdf, p. 12]`, or a link for web results. To try each tool:

- *"How many attention heads does the base Transformer use?"* → `search_documents`
- *"What is the latest stable Python version?"* → `web_search`
- *"How does the paper define attention, and what is this week's AI news?"* → both
- *"What time is it in Tokyo?"* → `get_current_time`
