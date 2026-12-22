"""EAXEE Architecture Specialist, an agent that answers questions from the EAXEE REST API.

    deployed = await deployed_metamodel(access)  # id, name, version and when it was deployed
    agent = await build_agent(access)            # once per repository and deployment: reads its metamodel
    async for event in ask(agent, access, history, question):
        ...                                    # ToolStarted, TextDelta, then Finished
"""
from .agent import AgentEvent, Finished, TextDelta, ToolStarted, ask, build_agent
from .eaxee_tools import DeployedMetamodel, EaxeeAccess, EaxeeError, deployed_metamodel

__all__ = [
    "AgentEvent",
    "DeployedMetamodel",
    "EaxeeAccess",
    "EaxeeError",
    "Finished",
    "TextDelta",
    "ToolStarted",
    "ask",
    "build_agent",
    "deployed_metamodel",
]
