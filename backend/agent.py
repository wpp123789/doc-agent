"""doc_agent: a Google ADK agent exposed over AG-UI with FastAPI.

Run with:  uvicorn agent:app --reload --port 8000
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI
from google.adk.agents import Agent
from google.adk.apps import App, ResumabilityConfig
from ag_ui_adk import ADKAgent, add_adk_fastapi_endpoint

# Load GOOGLE_API_KEY (and anything else) from backend/.env.
load_dotenv()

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
        "You are a helpful assistant. When the user asks what time it is "
        "somewhere, call the get_current_time tool with the city name."
    ),
    tools=[get_current_time],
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
