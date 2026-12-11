# EAXEE Architecture Specialist

One OpenAI Agents SDK agent explores the EAXEE metamodel, concrete objects, and architectures. Its four tools call the EAXEE REST API directly. The agent runs once, streams tool activity to the terminal, and prints the final answer. [OpenAI Agents SDK quickstart](https://openai.github.io/openai-agents-python/quickstart/)

## Run on Windows

Use Python 3.11 or newer. From the repository root in PowerShell, run the first-time setup if you need a virtual environment. Copy `.env.example` only when `.env` is missing.

```powershell
cd eaxee_agent
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Set `OPENAI_API_KEY` and `EAXEE_API_BASE_URL` in `eaxee_agent/.env`. Use the EAXEE host with any deployment prefix before `/rest/ai`. If your EAXEE instance requires bearer authentication, also set `EAXEE_API_TOKEN`. `OPENAI_MODEL` defaults to `gpt-5-mini`.

From `eaxee_agent`, run the demo.

```powershell
.\.venv\Scripts\python.exe main.py
```

Type your question at the `You:` prompt. The agent remembers the conversation, so you can answer its questions or ask follow-ups. Press Enter on an empty line to quit. The agent calls tools one at a time. The terminal prints each tool call with its arguments, followed by the answer. SDK tracing is enabled with sensitive trace data excluded.

## Tools

| Tool | API route | What it reads |
| --- | --- | --- |
| `list_concepts` | `GET /rest/ai/concepts` | Element and relationship types with optional attribute definitions and allowed connections. |
| `list_objects` | `GET /rest/ai/objects` | Concrete elements and relationships with optional stored attribute values and links. Searches default to elements unless IDs, a concept ID, or `kind=Relationship` is supplied. |
| `list_architectures` | `GET /rest/ai/architectures` | Architectures and their IDs. Accepts an optional name filter. |
| `query_objects` | `POST /rest/ai/objects/query` | Objects of one concept that match stored attribute comparisons. Accepts an optional architecture ID and extra attribute names to return. |

Use `query_objects` for conditions on stored values, including date ranges and numeric thresholds. Use the field name from the concept's attribute definitions and send dates as `YYYY-MM-DD`. The three GET endpoints return `total` and `items`.
