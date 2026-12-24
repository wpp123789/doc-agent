"""MCP server with one tool, web_search, backed by the Tavily Search API.

Run over stdio with:  python mcp_server/web_search_server.py
"""

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

# Load TAVILY_API_KEY from backend/.env, whatever folder the server is started from.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

TAVILY_URL = "https://api.tavily.com/search"
TIMEOUT_SECONDS = 15

mcp = FastMCP("web-search")


def error(message: str) -> dict:
    return {"status": "error", "error_message": message}


# structured_output=False: send the result once, as JSON text, not twice.
@mcp.tool(structured_output=False)
async def web_search(query: str, max_results: int = 5) -> dict:
    """Search the public web for current information.

    Use this for recent events, real-time facts (news, prices, versions, weather),
    or anything that is not in the user's uploaded documents.

    Args:
        query: What to search for, as a short, self-contained search query.
        max_results: How many results to return, from 1 to 20.

    Returns:
        A dict with "status" and either "results" (a list with "title", "url" and
        "content", a short snippet of the page) or an "error_message".
    """
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return error("Web search is not configured: set TAVILY_API_KEY in backend/.env.")

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(
                TAVILY_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "query": query,
                    "max_results": min(max(max_results, 1), 20),  # Tavily's limit is 20
                    "search_depth": "basic",
                },
            )
            response.raise_for_status()
    except httpx.TimeoutException:
        return error(f"Web search timed out after {TIMEOUT_SECONDS} seconds.")
    except httpx.HTTPStatusError as e:  # e.g. 401 bad key, 429 rate limit, 432 quota used up
        return error(f"Tavily returned HTTP {e.response.status_code}: {e.response.text[:300]}")
    except httpx.HTTPError as e:  # e.g. no network
        return error(f"Could not reach Tavily: {e}")

    return {
        "status": "success",
        "results": [
            {"title": r["title"], "url": r["url"], "content": r["content"]}
            for r in response.json()["results"]
        ],
    }


if __name__ == "__main__":
    mcp.run(transport="stdio")
