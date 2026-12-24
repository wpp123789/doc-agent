"""doc_agent: a Google ADK agent exposed over AG-UI with FastAPI.

Run with:  uvicorn agent:app --reload --port 8000
"""

import logging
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
from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters
from ag_ui_adk import ADKAgent, add_adk_fastapi_endpoint
from pypdf.errors import PyPdfError

from rag import ingest_pdf, search_documents

# Load GOOGLE_API_KEY (and anything else) from backend/.env.
load_dotenv()
logger = logging.getLogger(__name__)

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
# Nothing is started here: ADK connects when the agent first needs its tools.
web_search_toolset = SharedMcpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command=sys.executable,  # the same Python (and packages) as this app
            args=[str(Path(__file__).resolve().parent / "mcp_server" / "web_search_server.py")],
        ),
        # ADK also applies this to each tool call, so keep it above Tavily's 15 seconds.
        timeout=20,
    ),
    tool_filter=["web_search"],
)

# The ADK agent itself: model + instruction + tools.
root_agent = Agent(
    name="doc_agent",
    model="gemini-3.5-flash-lite",
    # A function, so the date is always today's: without it, the model searches for old news.
    instruction=lambda context: (
        f"Today is {date.today():%B %d, %Y}.\n"
        "You are a helpful assistant that answers questions using the user's uploaded "
        "documents and the web.\n"
        "Choosing tools:\n"
        "- Questions about the uploaded documents: call search_documents first.\n"
        "- Recent events, real-time facts, or anything not in the documents: call "
        "web_search.\n"
        "- Questions that need both: call both tools.\n"
        "- What time it is somewhere: call get_current_time with the city name.\n"
        "Using results:\n"
        "- Answer only from the tool results. search_documents always returns the "
        "closest chunks, even when they are unrelated, so check that they really "
        "answer the question.\n"
        "- Cite the source after each fact: documents as [file.pdf, p. 12], web pages "
        "as [title](url).\n"
        "- When you use both, keep them apart: one part for what the documents say, "
        "one part for what the web says, each with its own citations.\n"
        "- Never invent a source. If neither tool finds the answer, or a tool returns "
        "an error, say so instead of guessing."
    ),
    tools=[search_documents, get_current_time, web_search_toolset],
)

# Wrap the agent in an ADK App, then adapt it to the AG-UI protocol.
adk_app = App(
    name="doc_agent_app",
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True),
)
ag_ui_agent = ADKAgent.from_app(adk_app, user_id="local_user", use_in_memory_services=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield  # the app runs here
    await web_search_toolset.shutdown()  # on shutdown: end the MCP server process


# FastAPI app with the AG-UI endpoint at POST /ag-ui.
app = FastAPI(title="doc_agent", lifespan=lifespan)
add_adk_fastapi_endpoint(app, ag_ui_agent, path="/ag-ui")

# Let the frontend (a different origin) call /upload from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# A plain "def" endpoint: FastAPI runs it in a thread, so ingestion doesn't block the chat.
@app.post("/upload")
def upload(file: UploadFile) -> dict:
    """Ingest an uploaded PDF and return its number of chunks."""
    name = Path(file.filename or "").name
    if not name.lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    # PyPDFLoader needs a real file, so save the upload to a temporary folder.
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload.pdf"
        with path.open("wb") as out:
            shutil.copyfileobj(file.file, out)
        try:
            chunks = ingest_pdf(str(path), source=name)
        except PyPdfError:
            raise HTTPException(400, "This file is not a readable PDF.")
        except ValueError as e:  # e.g. a PDF without text
            raise HTTPException(400, str(e))
        except Exception:
            logger.exception("Ingesting %s failed", name)
            raise HTTPException(500, "Ingestion failed, see the backend log.")
    return {"filename": name, "chunks": chunks}
