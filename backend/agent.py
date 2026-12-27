"""doc_agent: a Google ADK agent exposed over AG-UI with FastAPI.

Run with:  uvicorn agent:app --reload --port 8000
"""

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.apps import App, ResumabilityConfig
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from ag_ui_adk import add_adk_fastapi_endpoint
from pypdf.errors import PyPdfError

import rag
from backend_guard import MAX_UPLOAD_BYTES, BackendGuard
from models import reliable_model
from settings import load_settings
from usage_limit import LimitedAgent, visitor_from_request
from verified_agent import VerifiedAgent

# Load GOOGLE_API_KEY (and anything else) from backend/.env.
load_dotenv()
logger = logging.getLogger(__name__)

# Stops the app here if a setting is missing or wrong.
settings = load_settings()

# Set VERIFY_ANSWERS=false in backend/.env to get answers without verification.
VERIFY_ANSWERS = os.getenv("VERIFY_ANSWERS", "true").strip().lower() != "false"

MAX_UPLOAD_PAGES = 50

# A few cities the demo tool knows about, mapped to IANA time zones.
CITY_TIMEZONES = {
    "new york": "America/New_York",
    "london": "Europe/London",
    "paris": "Europe/Paris",
    "beijing": "Asia/Shanghai",
    "shanghai": "Asia/Shanghai",
    "tokyo": "Asia/Tokyo",
    "sydney": "Australia/Sydney",
    "san francisco": "America/Los_Angeles",
}


def get_current_time(city: str) -> dict:
    """Get the current local time in a city.

    Args:
        city: Name of the city, for example "Tokyo" or "New York".

    Returns:
        A dict with "status" and either the local "time" or an "error_message".
    """
    tz_name = CITY_TIMEZONES.get(city.strip().lower())
    if tz_name is None:
        return {
            "status": "error",
            "error_message": f"Unknown city '{city}'. Known: {', '.join(CITY_TIMEZONES)}.",
        }
    now = datetime.now(ZoneInfo(tz_name))
    return {"status": "success", "city": city, "time": now.strftime("%Y-%m-%d %H:%M:%S %Z")}


async def search_documents(query: str) -> dict:
    # In a thread, so a slow search doesn't block the status updates and the turn's time limit.
    return await asyncio.to_thread(rag.search_documents, query)


search_documents.__doc__ = rag.search_documents.__doc__  # the model reads this


class SharedMcpToolset(McpToolset):
    """An McpToolset that stays connected until the app shuts down.

    ag_ui_adk closes the agent's toolsets after every chat message, which would
    cut off a web search still running in another chat. So close() does nothing.
    """

    async def close(self) -> None:
        pass

    async def shutdown(self) -> None:
        await super().close()


# MCP client: starts our web search server as a subprocess and talks to it over stdio.
# Nothing is started here: lifespan() connects, or ADK does when the agent needs its tools.
web_search_toolset = SharedMcpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,  # the same Python (and packages) as this app
            args=[str(Path(__file__).resolve().parent / "mcp_server" / "web_search_server.py")],
            # MCP passes on only a few variables, and in production there is no .env file to read.
            env={"TAVILY_API_KEY": os.getenv("TAVILY_API_KEY", "")},
        ),
        # For starting the server, which took 20 seconds with the 0.1 CPU of a free host. ADK also
        # applies it to each tool call, but there the server's own limit of 15 seconds comes first.
        timeout=60,
    ),
    tool_filter=["web_search"],
)

INSTRUCTION = """\
You are a helpful assistant that answers questions using the uploaded
documents and the web.

Tool rules:
1. For questions about the uploaded documents, call search_documents first.
2. If the user's question states a fact that the documents could confirm
   (for example a date, a number or a name from the paper), check it with
   search_documents before relying on it. If the documents contradict it,
   say so.
3. Use web_search for recent events, real-time facts, or anything the
   documents don't cover.
4. If a question needs both, use both tools.
5. When the user asks what time it is somewhere, call get_current_time with
   the city name.

Using results:
6. Answer only from the tool results. search_documents always returns the
   closest chunks, even when they are unrelated, so check that they really
   answer the question.
7. If a tool returns an error, say so instead of guessing.

Time-sensitive questions (latest, newest, most recent, current, now):
8. Always use web_search, even if you think you know the answer. Don't put a
   year in the query, unless the user gave one or it is the current year: an
   old year only finds old pages.
9. Don't just take the first result. Compare the dates and version numbers in
   all results, and use the newest one from a reliable source. Prefer official
   sources, such as the maker's own website, release notes or documentation,
   over blogs and news sites. Ignore results about plans or rumors.
10. If the results may be outdated, search once more for the official source.
11. Say what date the information is from, for example "as of" the date on the
    page. If the page has no date, say that the date is unclear. If sources
    contradict each other, say so and give the date of each one.

Citation rules:
12. Cite document facts as [file.pdf, p. 12].
13. Cite web facts as a markdown link: [page title](url). Always include the
    url. Remove tracking parameters from urls.
14. When you use both tools, keep the document part and the web part apart,
    each with its own citations.
15. Only cite sources that a tool returned for the current question. Never
    invent a source or a url. For a follow-up question, search again instead
    of relying on earlier answers.
16. If neither tool finds the answer, say you could not find it.

Style:
17. Answer only what was asked. Write math in plain text, not LaTeX.

Today's date is {today}.
"""

# The ADK agent itself: model + instruction + tools, plus the verification step.
root_agent = VerifiedAgent(
    name="doc_agent",
    model=reliable_model,
    verify_answers=VERIFY_ANSWERS,
    # A function, so the date is always today's: without it, the model searches for old news.
    instruction=lambda context: INSTRUCTION.format(today=f"{date.today():%B %d, %Y}"),
    tools=[search_documents, get_current_time, web_search_toolset],
)

# Wrap the agent in an ADK App, then adapt it to the AG-UI protocol.
adk_app = App(
    name="doc_agent_app",
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True),
)
ag_ui_agent = LimitedAgent.from_app(
    adk_app,
    user_id="local_user",
    use_in_memory_services=True,
    # A draft must not be shown before it is verified, so only stream text without verification.
    run_config_factory=lambda _: RunConfig(
        streaming_mode=StreamingMode.NONE if VERIFY_ANSWERS else StreamingMode.SSE
    ),
)
ag_ui_agent.settings = settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Start the MCP server now, so the first question doesn't have to wait for it.
    try:
        await web_search_toolset.get_tools()
    except Exception:
        logger.exception("Could not start the web search server, trying again with a question")
    yield  # the app runs here
    await web_search_toolset.shutdown()  # on shutdown: end the MCP server process


# FastAPI app with the AG-UI endpoint at POST /ag-ui.
app = FastAPI(title="doc_agent", lifespan=lifespan)
add_adk_fastapi_endpoint(
    app, ag_ui_agent, path="/ag-ui", extract_state_from_request=visitor_from_request
)

# The last one added runs first, so the browser can also read the errors of BackendGuard.
app.add_middleware(BackendGuard, secret=settings.shared_secret)
# Let the frontend (a different origin) call /upload from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    """For the hosting platform: the app is running. Doesn't call any other service."""
    return {"status": "ok"}


def upload_disabled() -> None:
    raise HTTPException(403, "Uploads are turned off.")


# A plain "def" endpoint: FastAPI runs it in a thread, so ingestion doesn't block the chat.
def upload(file: UploadFile) -> dict:
    """Ingest an uploaded PDF and return its number of chunks."""
    name = Path(file.filename or "").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    if (file.size or 0) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"The file is larger than {MAX_UPLOAD_BYTES // 1024**2} MB.")
    # PyPDFLoader needs a real file, so save the upload to a temporary folder.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload.pdf"
        with path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        try:
            chunks = rag.ingest_pdf(str(path), source=name, max_pages=MAX_UPLOAD_PAGES)
        except PyPdfError:
            raise HTTPException(400, "This file is not a readable PDF.")
        except ValueError as e:  # e.g. no text, or too many pages
            raise HTTPException(400, str(e))
        except Exception:
            logger.exception("Ingesting %s failed", name)
            raise HTTPException(500, "Ingestion failed, see the backend log.")
    return {"filename": name, "chunks": chunks}


# upload_disabled has no file parameter, so the body isn't read when uploads are off.
app.post("/upload")(upload if settings.enable_upload else upload_disabled)
