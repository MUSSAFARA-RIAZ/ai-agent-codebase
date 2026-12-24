# EAXEE Architecture Specialist

One OpenAI Agents SDK agent explores the EAXEE metamodel, concrete objects, and architectures. Its tools call the EAXEE REST API directly. It is a Python package: the messenger installs it and runs it behind its AI chat, and you can also chat with it in the terminal. [OpenAI Agents SDK quickstart](https://openai.github.io/openai-agents-python/quickstart/)

## Use as a library

The messenger installs the package from this repository at a tagged version and calls three functions:

```python
from eaxee_agent import (EaxeeAccess, Finished, TextDelta, ToolStarted, ask, build_agent, deployed_metamodel,
                         find_architecture)

access = EaxeeAccess(token=user_token)     # the user's signed token from GET /rest/messenger/token
deployed = await deployed_metamodel(access)  # id, name, version and when it was deployed
agent = await build_agent(access)            # once per repository and deployment: reads its metamodel
architecture = await find_architecture(access, architecture_id)  # the chat's; None if users can't work in it
chat = EaxeeAccess(token=user_token, architecture=architecture)
async for event in ask(agent, chat, history, question):
    ...                                    # ToolStarted, TextDelta, then Finished with the answer and tokens
```

Keep one agent per repository with the deployed metamodel read before building it, and build a new one when `deployed_metamodel` returns something else: another metamodel, another version, or a new deployment of the same one. The check is one quick call, so make it before every question.

EAXEE reads the user and the repository from the token, so the agent only sees what that user can see. With an `architecture`, every object lookup stays in that architecture, whatever the model asks for, and the agent answers about it without asking which one; without it (as in the terminal chat) the agent searches every architecture and asks when matches come from several. `history` holds the earlier questions and answers as `{"role", "content"}` messages. The process needs `OPENAI_API_KEY` and `EAXEE_API_BASE_URL` in its environment; `OPENAI_MODEL` defaults to `gpt-5.4-mini-2026-03-17`. SDK tracing is on with sensitive data excluded; set `OPENAI_AGENTS_DISABLE_TRACING=1` to turn it off.

To release a change, bump `version` in `pyproject.toml`, tag the commit (`v0.2.0`), and change the tag in the messenger's `requirements.txt`.

## Run on Windows

Use Python 3.11 or newer. From the repository root in PowerShell, run the first-time setup if you need a virtual environment. Copy `.env.example` only when `.env` is missing.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[cli]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `OPENAI_API_KEY`, `EAXEE_API_BASE_URL` and `EAXEE_API_TOKEN` in `.env`. Use the EAXEE host with any deployment prefix before `/rest/ai`. `/rest/ai` needs a user token: log in to EAXEE in the browser, open `<EAXEE host>/rest/messenger/token`, and copy `token` into `EAXEE_API_TOKEN`. It lasts 15 minutes and covers the repository you logged in to.

Run the demo from the repository root.

```powershell
.\.venv\Scripts\python.exe -m eaxee_agent
```

Type your question at the `You:` prompt. The agent remembers the earlier questions and answers, so you can answer its questions or ask follow-ups. Press Enter on an empty line to quit. The agent calls tools one at a time. The terminal prints each tool call with its arguments, followed by the answer.

## Test run

`evals/run_tests.py` asks the questions from [docs/test-questions.md](docs/test-questions.md) against the live test data, each in a fresh conversation. It checks that each answer names the expected objects and prints pass or fail, tool calls, tokens, and seconds per question. Every question is a paid model run. Each run saves two files to `evals/results/`, which git ignores: a `.txt` with where each search started, the path it took, and the links it did not explore, and a `.json` with the full answers.

```powershell
.\.venv\Scripts\python.exe -m evals.run_tests               # all questions once
.\.venv\Scripts\python.exe -m evals.run_tests --repeat 3    # each question 3 times, to find flaky ones
.\.venv\Scripts\python.exe -m evals.run_tests --only 3 6    # just questions 3 and 6
```

## Tools

| Tool | API route | What it reads |
| --- | --- | --- |
| `list_concepts` | `GET /rest/ai/concepts` | Element and relationship types with optional attribute definitions and allowed connections. |
| `list_objects` | `GET /rest/ai/objects` | Concrete elements and relationships with optional stored attribute values and links. Without `kind` or a concept ID, both kinds are listed. |
| `list_architectures` | `GET /rest/ai/architectures` | Architectures users work in and their IDs. Accepts an optional name filter. |
| `query_objects` | `POST /rest/ai/objects/query` | Objects of one or more concepts that match stored attribute comparisons, searched with the same filters and returned per concept. Accepts an optional architecture ID and extra attribute names to return. |
| `traverse_objects` | `POST /rest/ai/objects/traverse` | Follows a planned path of connections from start objects and returns the objects reached, nearest first, with their paths. |

Use `query_objects` for conditions on stored values, including date ranges and numeric thresholds. Use the field name from the concept's attribute definitions and send dates as `YYYY-MM-DD`. The three GET endpoints return `total` and `items`.
