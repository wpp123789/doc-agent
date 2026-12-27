# DocAgent

A question-answering agent for your PDFs and the web. It cites its sources, and **checks every
answer against the evidence it retrieved before showing it**.

**[Live demo](https://doc-agent-lime.vercel.app)**. The server sleeps when nobody uses it, so the first
answer after a break can take up to 2 minutes.

Built with Google ADK, MCP, Supabase pgvector, CopilotKit and Next.js.

## Highlights

- **Agentic RAG.** The agent decides whether to search the documents, the web, or both, and can
  search again with a different query.
- **Its own MCP server** for web search, connected over stdio.
- **Two-step verification.** Code checks that every citation exists; an LLM judge checks that the
  evidence supports every claim. Unsupported parts are removed, or the agent abstains.
- **Measured, including what didn't work.** An evaluation showed that one of my own checks made
  answers worse, so I removed it. See [Evaluation](#evaluation).
- **Built for failures.** Retries, a fallback model, search limits and a time limit per question.
- **Safe to publish.** Daily question limits, a backend that only accepts its own frontend, and no
  uploads. See [Public demo](#public-demo).

## Architecture

```mermaid
flowchart LR
    U["Browser<br/>Next.js + CopilotKit"] -->|AG-UI| A["FastAPI<br/>Google ADK agent"]
    A -->|function tool| S["search_documents"]
    S --> DB[("Supabase<br/>pgvector")]
    A -->|MCP over stdio| M["web_search server"]
    M --> T["Tavily Search API"]
    A -->|draft + evidence| V["Verifier"]
    V -->|checked answer| U
```

| Part | Technology |
| --- | --- |
| Frontend | Next.js, TypeScript, Tailwind, CopilotKit |
| Agent | Google ADK (Python 3.12), served over AG-UI with FastAPI |
| Models | `gemini-3.5-flash-lite` for the agent and the judge, `gemini-3.1-flash-lite` as fallback |
| Retrieval | LangChain PDF loading and splitting, `gemini-embedding-001`, pgvector with an HNSW index |
| Web search | MCP server built with the official Python SDK, calling Tavily |

## How it works

**1. Ingestion.** A PDF is split into chunks of 1,000 characters with 150 overlap. Each chunk is
embedded (768 dimensions) and stored with its file name and page number.

**2. Answering.** The agent picks its tools:

| Tool | Returns | Limit per question |
| --- | --- | --- |
| `search_documents` | the 4 closest chunks by cosine similarity, with file and page | 4 calls |
| `web_search` | titles, URLs and page excerpts | 3 calls |
| `get_current_time` | the local time in a city (small demo tool) | none |

**3. Verification.** The draft stays on the server while it goes through three steps:

1. **Citation check (code).** Every `[file.pdf, p. 5]` and web link must match a source that was
   retrieved for this question. Missing URLs are filled in when the title matches a result.
2. **Claim check (LLM judge).** The answer is split into claims, each labeled `supported`,
   `partially_supported` or `not_supported`.
3. **Policy (code).** Keep the answer, remove unsupported parts, or abstain. The judge only labels;
   code decides. A correction can delete text but never add any.

## Evaluation

The rules were written before the runs, and wrong answers were never run again. Full reports:
[baseline](backend/eval/BASELINE.md), [stress test](backend/eval/STRESS.md),
[held-out test](backend/eval/HOLDOUT.md) and [scoring rules](backend/eval/SCORING.md).

### Held-out test: 16 new questions

| | Draft | After verification |
| --- | --- | --- |
| Correct answers | 11/16 | **12/16** |
| Valid citations | 17/22 | **21/21** |

- Verification fixed 1 answer and broke none.
- Median time was 7.3 s per question, of which 1.3 s was verification.
- The right page was in the top 4 results of the first search for 7 of 9 questions.

This is one run on a small sample. It measures commit `40c7d94`, before the search limits and small
fixes to links and formatting were added.

### The check I removed

I had added a string-matching "guard" that rejected claims whose numbers or names weren't literally
in the evidence. The 24-question baseline showed that it hurt. All three versions use the same drafts:

| Version | Correct answers |
| --- | --- |
| Draft, no verification | 20/24 |
| Citation check + judge | **21/24** |
| Citation check + judge + guard | 17/24 |

It rejected correct answers over formatting, such as "SQuAD v2.0" against "SQuAD 2.0". Before deciding,
I set a rule for keeping it and tested both checks on 30 correct sentences and the same 30 with one
injected error:

| | Errors caught | False alarms |
| --- | --- | --- |
| Judge | 30/30 | 1/30 |
| Guard | 8/30 | 5/30 |

The guard caught nothing that the judge missed, so I deleted it.

### What verification doesn't catch

In the held-out test, the judge accepted all 3 answers that were still wrong. It compares an answer
with the retrieved evidence, so it can't tell when that evidence is outdated or when the right passage
was never found. Injected errors are also easier to spot than real ones. **The next gains should come
from retrieval, not from more verification.**

## Public demo

The public version answers questions about the two papers in [`docs/`](docs) and the web. Visitors
don't need an account, so limits protect the API keys:

| Limit | Default |
| --- | --- |
| Questions per day, all visitors | 30 |
| Questions per day, one visitor | 10 |
| Questions at the same time | 2 |
| Length of a question | 500 characters |

- **Counting.** One Postgres function checks and counts in a single step, so simultaneous questions
  can't pass the limit and a restart doesn't reset it. If counting fails, the question is refused.
- **Visitors** are recognized by a salted hash of their IP address. The address itself isn't stored.
- **Access.** The backend only accepts requests with a secret that the Next.js server adds. The browser
  never sees it.
- **Uploads are off** by default, because everyone shares the same documents. When turned on for local
  use, a PDF can have up to 10 MB and 50 pages.

[DEPLOY.md](DEPLOY.md) has the steps and all settings.

## Engineering notes

- **Runaway searches.** One question triggered 17 searches and used up the rate limit. A limit in
  code now caps them, and a repeated query reuses its earlier result.
- **MCP connection closed too early.** The AG-UI adapter closed the toolset after every message,
  which could cut off a search in another chat. A small subclass keeps one shared connection open.
- **Overloaded models.** Some Gemini models hung or returned 503. Each call now has a timeout and
  retries, then moves to the fallback model. A question ends after 55 seconds at most.
- **Broken corrections.** Removing one unsupported number could leave half a sentence. Now only whole
  clauses, list items or parentheses are cut; otherwise the full sentence goes.

## Limitations

- Questions about the "latest" version or event can still get an outdated answer.
- Retrieval is vector search only. Next steps: hybrid search and a reranker.
- The same model writes and judges the answers, so both can share a blind spot.
- Answers appear all at once, because a draft isn't shown before it is checked.
- Scanned PDFs without a text layer aren't supported.
- There are no user accounts: everyone using one instance shares the same documents.

## Run it locally

You need Python 3.12, Node.js 20 or later, and keys for
[Gemini](https://aistudio.google.com/apikey), [Supabase](https://supabase.com) and
[Tavily](https://app.tavily.com).

**1. Database (once).** In the Supabase SQL Editor, run
[`backend/sql/001_documents.sql`](backend/sql/001_documents.sql). Then copy the project URL and a
secret key (`sb_secret_...`). The secret key bypasses all access rules, so use it only in the backend.

**2. Backend**

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then add your keys, and set ENABLE_UPLOAD=true to upload PDFs
uvicorn agent:app --reload --port 8000
```

The agent starts the MCP server by itself. The daily limits only apply in production.

**3. Frontend**, in a second terminal

```bash
cd frontend
npm install
cp .env.example .env.local    # set NEXT_PUBLIC_ENABLE_UPLOAD=true to show the upload button
npm run dev
```

Open http://localhost:3000, upload a PDF and ask a question. Two papers to try are in [`docs/`](docs).

### Useful commands

Run these from `backend/` with the virtual environment active:

```bash
python -m unittest discover tests      # offline tests, no API keys needed
python ingest.py ../docs/<file>.pdf    # add a PDF from the command line
adk web . --port 8001                  # inspect every tool call
npx @modelcontextprotocol/inspector python mcp_server/web_search_server.py   # test the MCP server
```

Set `VERIFY_ANSWERS=false` in `backend/.env` to turn verification off.

## Project structure

```
backend/
├── agent.py            agent, instruction, tools and FastAPI endpoints
├── verified_agent.py   runs verification, shows progress, limits the time
├── verification.py     LLM judge, policy and log
├── citations.py        evidence and citation check
├── search_limit.py     search limits per question
├── models.py           retries, timeouts and the fallback model
├── rag.py              PDF ingestion and vector search
├── settings.py         environment variables, checked at startup
├── backend_guard.py    shared secret and request size
├── usage_limit.py      question limits of the public demo
├── Dockerfile          production image
├── mcp_server/         web search MCP server
├── sql/                tables, vector search and question counter
├── eval/               questions, scoring and reports
└── tests/              offline tests
frontend/app/           chat, introduction, upload button, progress and verification badge
docs/                   sample PDFs
```

## Acknowledgements

The frontend and AG-UI wiring started from the official
[ADK + CopilotKit guide](https://adk.dev/integrations/copilotkit/). The verification idea builds on
TrustRAG, my earlier project on claim-level verification.
