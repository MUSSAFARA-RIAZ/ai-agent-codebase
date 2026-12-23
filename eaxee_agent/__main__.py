"""Terminal chat with the agent: python -m eaxee_agent (settings in .env at the repository root)."""
import asyncio
import logging

from .agent import Finished, ToolStarted, ask, build_agent, local_access


async def main() -> None:
    logging.basicConfig(format="%(message)s")
    logging.getLogger("eaxee_agent").setLevel(logging.INFO)
    access = local_access()
    specialist = await build_agent(access)
    print("Ask a question about your architecture. Press Enter on an empty line to quit.")
    history: list[dict[str, str]] = []
    while True:
        question = input("\nYou: ").strip()
        if not question:
            break

        async for event in ask(specialist, access, history, question):
            if isinstance(event, ToolStarted):
                print(f"Calling {event.tool} with {event.arguments}", flush=True)
            elif isinstance(event, Finished):
                print(f"\nAgent: {event.answer}", flush=True)
                # Earlier questions and answers let the agent use them, such as the chosen architecture.
                history += [{"role": "user", "content": question}, {"role": "assistant", "content": event.answer}]


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as error:  # missing settings or an unreadable metamodel
        raise SystemExit(str(error))
