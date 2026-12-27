"""Limits the searches per question, and doesn't run the same search twice. Plain code, no LLM."""

import asyncio
from typing import Any

from google.adk.tools import BaseTool, ToolContext

MAX_SEARCHES = {"search_documents": 4, "web_search": 3}


class SearchLimiter:
    """Tool callbacks for an ADK agent. All chats share one agent, so each turn has its own count."""

    def __init__(self) -> None:
        # {turn id: {(tool name, query): its result, once the search is done}}
        self._turns: dict[str, dict[tuple[str, str], asyncio.Future]] = {}

    def start_turn(self, turn_id: str) -> None:
        self._turns[turn_id] = {}

    def end_turn(self, turn_id: str) -> None:
        self._turns.pop(turn_id, None)

    async def before_tool(
        self, tool: BaseTool, args: dict[str, Any], tool_context: ToolContext
    ) -> Any | None:
        """Return a result to skip the search, or None to run it."""
        if tool.name not in MAX_SEARCHES:
            return None
        searches = self._turns[tool_context.invocation_id]
        key = (tool.name, args.get("query", ""))
        if key in searches:
            # The same search may still be running: Gemini can ask for several at once.
            return await searches[key]
        limit = MAX_SEARCHES[tool.name]
        if sum(name == tool.name for name, _ in searches) >= limit:
            # Not "error": the agent would tell the user that the tool failed.
            return {
                "status": "limit_reached",
                "message": f"No search was run: {tool.name} can only be used {limit} times per "
                "question. Don't call it again. Answer from the results you already have. If they "
                "don't contain the answer, say that you could not find it.",
            }
        searches[key] = asyncio.get_running_loop().create_future()
        return None

    async def after_tool(
        self, tool: BaseTool, args: dict[str, Any], tool_context: ToolContext, tool_response: Any
    ) -> None:
        """Keep the result, in case the agent asks for the same search again."""
        search = self._turns.get(tool_context.invocation_id, {}).get(
            (tool.name, args.get("query", ""))
        )
        if search and not search.done():
            search.set_result(tool_response)
