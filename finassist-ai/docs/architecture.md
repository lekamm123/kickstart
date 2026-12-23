# Architecture

FinAssist AI answers personal finance questions by routing them to specialist
agents. Python does the arithmetic, a vector database supplies the sources, and
a deterministic check runs before any answer is returned.

## System

```mermaid
flowchart LR
    U[User] --> UI[Streamlit UI]
    UI -->|REST only| API[FastAPI]
    API --> G[LangGraph workflow]
    API --> S[(Profiles and sessions, in memory)]
    G --> LLM[LLM provider: fixture or OpenAI]
    G --> T[Financial calculators]
    G --> R[Retriever]
    G --> D[Data adapters]
    R --> Q[(Qdrant)]
    D --> F[FRED]
    D --> A[Alpha Vantage]
    I[Ingestion] --> Q
```

In demo mode the LLM, embeddings, FRED and Alpha Vantage are replaced by
deterministic fixtures. LangGraph, Qdrant, the calculators and the guardrails
are the same code in both modes.

## Workflow

```mermaid
flowchart TD
    START([Question]) --> V{Input guardrail}
    V -->|Unsafe| SYN[Synthesis]
    V -->|Safe| SUP[Supervisor builds a RoutePlan]
    SUP --> D{Dispatch}
    D --> B[Budget]
    D --> RT[Retirement]
    D --> RS[Research]
    D --> INV[Investment]
    D --> DG[Debt and goals]
    B --> D
    RT --> D
    RS --> D
    INV --> D
    DG --> D
    D -->|No tasks left, or clarification needed| SYN
    SYN --> C[Compliance check, one repair]
    C --> FIN[Finalize] --> DONE([ChatResponse])
```

- **A refusal is final.** An unsafe request skips the supervisor and every
  specialist, so no model can turn it back into an answer.
- **Execution is sequential and bounded.** A plan has at most four tasks, each
  specialist runs at most once, and `MAX_GRAPH_STEPS` caps the whole turn.
- **Missing figures are requested.** If no specialist has the inputs it needs,
  the turn becomes a clarification that names them.
- **A failed specialist makes the turn `partial`**, never `success`.

## Responsibilities

| Component | Does | Does not |
|---|---|---|
| Supervisor | Picks specialists, extracts stated figures | Answer or calculate |
| Specialists | Call tools, return typed results | See each other's output |
| Calculators (`app/tools`) | All arithmetic, in `Decimal` | Call an LLM |
| Synthesis | Combines findings into one answer | Add figures or sources |
| Compliance | Checks dollar figures, citations and phrasing | Rely on LLM self-review |
| UI | Calls the API and displays results | Calculate or call providers |

## Knowledge base

`data/sources.yaml` lists the documents that may be ingested. Each one is split
into chunks of about 500 tokens (estimated at four characters per token) with an
80-token overlap, embedded with its title, and stored in Qdrant.

- Chunk IDs are deterministic, so ingesting twice changes nothing.
- The collection name includes the embedding model and dimension, so fixture
  and real embeddings never mix.
- Retrieval takes eight candidates, drops those below a score floor or below
  half the best score, and keeps up to four chunks, two per document.
- A citation is only valid if its chunk was retrieved for that request.

The corpus is ten short synthetic documents written for this project. They are
not official publications, and their links are placeholders.
