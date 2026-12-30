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
    R --> Q[(FAISS)]
    D --> F[FRED]
    D --> A[Alpha Vantage]
    D --> N[SerpApi, Tavily as backup]
    I[Ingestion] --> Q
    CD[Claude Desktop] -->|MCP| MS[MCP server]
    MS -->|REST only| API
```

In demo mode the LLM, FRED, Alpha Vantage and news search are replaced by
deterministic fixtures. LangGraph, MiniLM search, FAISS, the calculators and the guardrails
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
    D --> P[Portfolio]
    D --> M[Market]
    D --> N[News]
    D --> TX[Tax]
    B --> D
    RT --> D
    RS --> D
    INV --> D
    DG --> D
    P --> D
    M --> D
    N --> D
    TX --> D
    D -->|No tasks left, or clarification needed| SYN
    SYN --> C[Compliance check, one repair]
    C --> FIN[Finalize] --> DONE([ChatResponse])
```

- **A refusal is final.** An unsafe request skips the supervisor and every
  specialist, so no model can turn it back into an answer.
- **Execution is sequential and bounded.** A plan has at most four tasks, each
  specialist runs at most once, and `MAX_GRAPH_STEPS` caps the whole turn.
- **Gaps are named.** If the question clearly covers a topic that no specialist handled, the
  answer starts its warnings with a note. The check uses fixed patterns, so it can miss some.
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

## Inside a specialist

Every specialist is a subclass of `BaseAgent` (`app/agents/base.py`). It gives its name and one
method, `handle`; the base class does the rest.

```mermaid
classDiagram
    class BaseAgent {
        <<abstract>>
        +name
        +run(request) AgentResult
        +handle(request)* AgentResult
        #phrase(question, evidence)
        #retrieve(query)
        #explain(question, chunks)
        #answer_from_sources(question)
    }
    BaseAgent <|-- BudgetAgent
    BaseAgent <|-- RetirementAgent
    BaseAgent <|-- ResearchAgent
    BaseAgent <|-- InvestmentAgent
    BaseAgent <|-- DebtGoalsAgent
    BaseAgent <|-- PortfolioAgent
    BaseAgent <|-- MarketAgent
    BaseAgent <|-- NewsAgent
    BaseAgent <|-- TaxAgent
    BaseAgent --> AgentServices : model, search and data
```

- `run` times and logs the work. If `handle` fails unexpectedly, only that part of the answer is lost
  and the turn becomes `partial`.
- `AgentServices` holds the model, search and data connections. They never enter the graph state.
- `app/agents/registry.py` lists the nine classes, and the graph is built from that list.

## Async and external services

Agents, model calls, adapters and routes are async. Embedding a question runs in a worker
thread, so a slow search does not hold up other requests.

Quotes, news and indicators are cached for 30 minutes. The Alpha Vantage adapter waits
just over a second between requests, as the free plan requires, and stops at 25 a day.
Failed connections and server errors are retried with exponential backoff (`app/integrations/retry.py`);
refused requests are not. If a quote cannot be refreshed, the earlier one is shown and marked. If there is none, sample data is shown with a warning. The daily count starts again
when the API restarts.

## Knowledge base

`data/sources.yaml` lists the documents that may be ingested. Each one is split
into chunks of about 180 tokens for MiniLM, or 500 for other models, with a 16%
overlap. Chunks are embedded with their title and held in a FAISS index in memory, or in Qdrant.

- Chunk IDs are deterministic, so ingesting twice changes nothing.
- The collection name includes the embedding model and dimension, so fixture
  and real embeddings never mix.
- Retrieval takes eight candidates, drops those below a score floor or below
  half the best score, and keeps up to four chunks, two per document.
- A citation is only valid if its chunk was retrieved for that request.

The corpus is 102 short articles written for this project. They are not official
publications. Each new article links to an official page for checking.
