# Deploying the public demo

The backend runs on [Render](https://render.com) (Docker) and the frontend on
[Vercel](https://vercel.com). There is no password. Uploads are off, and daily limits protect the
API keys.

```
Browser -> Next.js server (Vercel) -> FastAPI (Render) -> Gemini, Tavily, Supabase
                 adds the shared secret and the visitor's IP address
```

## Before you start

- **Documents.** Visitors can search everything in the `document_chunks` table. Check that it only has
  the two papers:
  `select metadata->>'source' as file, count(*) from document_chunks group by 1;`
- **Secrets.** Generate two different values, each with `openssl rand -hex 32`: one for
  `BACKEND_SHARED_SECRET` and one for `VISITOR_HASH_SALT`. Keep them out of the repository.
- **Spending.** Set a budget or quota at Google and Tavily too. The limits here count questions, and
  one question makes several API calls.

## 1. Database

In the Supabase SQL Editor, run
[`backend/sql/002_question_limits.sql`](backend/sql/002_question_limits.sql)
(and [`001_documents.sql`](backend/sql/001_documents.sql) first, if the project is new). Without it,
the backend refuses every question.

## 2. Backend on Render

1. Create a **Web Service** from the repository.
2. Set **Root Directory** to `backend` and **Language** to `Docker`.
3. Choose the **Free** instance type. Never use more than one instance: the limit on simultaneous
   questions and the chat sessions are in the memory of one process.
4. Set **Health Check Path** to `/health`.
5. Add the variables below and deploy.
6. Open `https://<backend>/health`. It should show `{"status":"ok"}`.

| Variable | Required | Meaning |
| --- | --- | --- |
| `GOOGLE_API_KEY` | yes | Gemini |
| `SUPABASE_URL` | yes | project URL |
| `SUPABASE_SECRET_KEY` | yes | bypasses all access rules: backend only |
| `TAVILY_API_KEY` | yes | web search |
| `BACKEND_SHARED_SECRET` | yes | same value as on Vercel, at least 32 characters |
| `VISITOR_HASH_SALT` | yes | for hashing IP addresses, at least 32 characters |
| `DAILY_LIMIT_TOTAL` | no | questions per day for everyone, default 30 |
| `DAILY_LIMIT_PER_VISITOR` | no | questions per day for one visitor, default 10 |
| `MAX_CONCURRENT_QUESTIONS` | no | questions at the same time, default 2 |
| `MAX_QUESTION_CHARS` | no | default 500 |
| `VERIFY_ANSWERS` | no | default `true` |
| `FRONTEND_ORIGIN` | no | sites whose browsers may call `/upload`. Not needed while uploads are off |
| `ENABLE_UPLOAD` | no | leave it out. `/upload` has no login, so anyone could add or replace documents |

The Dockerfile sets `APP_ENV=production`, and Render sets `PORT`. If a required variable is missing,
the backend stops at startup and the log names the variable.

## 3. Frontend on Vercel

1. Import the repository and set **Root Directory** to `frontend`.
2. Add the variables below **before** the first build. Without them, the build fails on purpose.
3. In the settings for environment variables, keep access to **System Environment Variables** turned
   on. The app needs `VERCEL` to trust the IP address header. Without it, all visitors share one limit.
4. Deploy.

| Variable | Required | Meaning |
| --- | --- | --- |
| `ADK_AG_UI_URL` | yes | `https://<backend>/ag-ui`, with `https` |
| `BACKEND_SHARED_SECRET` | yes | same value as on Render. Never give it a `NEXT_PUBLIC_` name |

Leave out `NEXT_PUBLIC_ENABLE_UPLOAD` and `NEXT_PUBLIC_BACKEND_URL`. They are for local uploads.

## 4. Check the live site

- Ask one of the example questions. You should get an answer with a verification badge.
- In Supabase, `select * from question_counts;` shows two rows for today: `all`, and a hash.
- Ask from a second network, such as your phone without Wi-Fi. This adds one more hash. If it
  doesn't, check step 3 of the frontend.
- `curl -X POST https://<backend>/ag-ui` returns 401, and `curl -X POST https://<backend>/upload`
  returns 403.

## Good to know

- **Slow start.** Render stops a free service after 15 minutes without traffic. In a test with 0.1 CPU
  and 512 MB, like the free instance, the app needed about 90 seconds to start.
- **Memory.** In the same test the backend used about 240 MB after starting and at most 266 MB while
  answering, including the web search process. The free instance has 512 MB.
- **Restarts** clear the chat sessions, so a follow-up question loses its context. The daily counts
  stay, because they are in Supabase. Days start at midnight UTC.
- **Privacy.** The IP address goes from Vercel to the backend, which stores only a salted hash and
  deletes it after about a week. Questions are not logged, but Google and Tavily receive them.
- **Turning the demo off.** Set `DAILY_LIMIT_TOTAL` to `0` on Render.
- **Changing the shared secret.** Change it on both sides and redeploy both. Questions fail in between.
