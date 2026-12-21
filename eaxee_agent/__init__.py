"""EAXEE Architecture Specialist, an agent that answers questions from the EAXEE REST API.

    agent = await build_agent(access)          # once per repository: reads its metamodel
    async for event in ask(agent, access, history, question):
        ...                                    # ToolStarted, TextDelta, then Finished
"""
from .agent import AgentEvent, Finished, TextDelta, ToolStarted, ask, build_agent
from .eaxee_tools import EaxeeAccess, EaxeeError

__all__ = [
    "AgentEvent",
    "EaxeeAccess",
    "EaxeeError",
    "Finished",
    "TextDelta",
    "ToolStarted",
    "ask",
    "build_agent",
]
