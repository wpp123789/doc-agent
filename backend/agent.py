"""doc_agent: a Google ADK agent exposed over AG-UI with FastAPI.

Run with:  uvicorn agent:app --reload --port 8000
"""

import logging
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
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


# The ADK agent itself: model + instruction + tools.
root_agent = Agent(
    name="doc_agent",
    model="gemini-3.5-flash-lite",
    instruction=(
        "You are a helpful assistant that answers questions about uploaded documents.\n"
        "For any question about the documents, call search_documents first. Answer "
        "only from the returned chunks, and cite the source file and page after each "
        "fact, like [file.pdf, p. 12]. The search always returns the closest chunks, "
        "even when they are unrelated: if none of them answers the question, say you "
        "could not find it in the documents instead of guessing.\n"
        "When the user asks what time it is somewhere, call get_current_time with "
        "the city name."
    ),
    tools=[search_documents, get_current_time],
)

# Wrap the agent in an ADK App, then adapt it to the AG-UI protocol.
adk_app = App(
    name="doc_agent_app",
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True),
)
ag_ui_agent = ADKAgent.from_app(adk_app, user_id="local_user", use_in_memory_services=True)

# FastAPI app with the AG-UI endpoint at POST /ag-ui.
app = FastAPI(title="doc_agent")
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
