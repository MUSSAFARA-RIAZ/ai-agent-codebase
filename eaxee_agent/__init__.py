"""EAXEE Architecture Specialist, an agent that answers questions from the EAXEE REST API.

    deployed = await deployed_metamodel(access)  # id, name, version and when it was deployed
    agent = await build_agent(access)            # once per repository and deployment: reads its metamodel
    architecture = await find_architecture(access, "ARCH_2")  # None unless users can work in it
    chat = EaxeeAccess(token, architecture)      # object lookups stay in the chat's architecture
    async for event in ask(agent, chat, history, question):
        ...                                    # ToolStarted, TextDelta, then Finished
"""
from .agent import AgentEvent, Finished, TextDelta, ToolStarted, ask, build_agent
from .eaxee_tools import (Architecture, DeployedMetamodel, EaxeeAccess, EaxeeError, deployed_metamodel,
                          find_architecture)

__all__ = [
    "AgentEvent",
    "Architecture",
    "DeployedMetamodel",
    "EaxeeAccess",
    "EaxeeError",
    "Finished",
    "TextDelta",
    "ToolStarted",
    "ask",
    "build_agent",
    "deployed_metamodel",
    "find_architecture",
]
