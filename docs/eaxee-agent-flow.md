# EAXEE AI Assistant

The EAXEE AI Assistant is a read-only copilot for enterprise architects. Ask it about architectures, concepts, objects, and relationships in plain language. It uses the EAXEE AI Adapter to look up relevant records and explain what the available data shows.

## Architecture

```mermaid
flowchart LR
    Request([User request]) --> LLM
    Decision -->|No| Answer([Final answer])

    subgraph Agent[AI Agent]
        LLM[LLM] --> Thinking[Thinking]
        Thinking --> Decision{Use tool?}
        Decision -->|Yes| Tools["Agent tools<br/>list_concepts<br/>list_architectures<br/>list_objects<br/>query_objects"]
        Tools -->|Tool result| LLM
    end

    subgraph Platform[EAXEE]
        Adapter["EAXEE AI Adapter<br/>GET /rest/ai/concepts<br/>GET /rest/ai/architectures<br/>GET /rest/ai/objects<br/>POST /rest/ai/objects/query"] <--> Application[EAXEE]
        Application <--> Database[(Database)]
    end

    Tools <-->|Read-only REST| Adapter
    style Agent stroke-dasharray: 4 4
    style Platform stroke-dasharray: 4 4
```

## How the copilot works

1. **Understand the request.** The LLM identifies what the user wants to know, the scope of the question, and which details are already available.
2. **Decide whether to use a tool.** If more EAXEE data is needed, the agent chooses one tool and sends the most specific supported filters it can justify. The tool calls the AI Adapter over REST. EAXEE handles the request and its database access.
3. **Inspect the result.** The tool returns its result to the LLM. The agent can use returned IDs or field definitions to narrow the next call. It repeats the loop only while another call can help answer the question.
4. **Answer with the available evidence.** Once it can answer, the agent summarizes what it found and identifies any missing data or incomplete search coverage that affects the conclusion.

## Agent tools and adapter routes

| Agent tool | EAXEE AI Adapter route | What it helps answer |
| --- | --- | --- |
| `list_concepts` | `GET /rest/ai/concepts` | Which element or relationship types exist, and what attributes or connections do those types define? |
| `list_architectures` | `GET /rest/ai/architectures` | Which architecture matches a name, and what ID can scope an object search? |
| `list_objects` | `GET /rest/ai/objects` | Which concrete objects match known IDs or filters, and what values or links do they have? |
| `query_objects` | `POST /rest/ai/objects/query` | Which objects of the given concepts match conditions on stored values, such as a date range or numeric threshold? |

## Example

For “Which applications are nearing end of life in this architecture?”, the agent can resolve the architecture and application concept if their IDs are unknown, confirm the relevant date field, and query it within the requested range. The answer can include the matching applications and their dates, along with any limits on coverage.
