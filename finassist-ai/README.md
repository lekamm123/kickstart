# FinAssist AI

A multi-agent personal finance **education** assistant built as a capstone project.
It interprets user questions, retrieves financial education material (RAG),
integrates external economic/market data, runs deterministic financial calculations,
and produces personalized, source-grounded explanations.

> **Disclaimer:** FinAssist AI is an educational demonstration, not a financial
> advisor. It does not execute trades, recommend specific securities, or replace
> a licensed financial professional. All demo profiles and data are synthetic.

## The three core capstone requirements

| Requirement | Implementation |
|---|---|
| Multi-agent architecture (LangGraph) | `app/workflows/graph.py` — a real `StateGraph`: supervisor routes to budget / retirement / research / investment / debt-goals specialists, then synthesis and compliance nodes |
| RAG with a vector database (Qdrant) | `app/rag/` — ingestion CLI, overlapping chunks, embedding adapters, Qdrant collection, citation-grounded retrieval |
| External API integration | `app/integrations/` — FRED (P0) and Alpha Vantage (P1) adapters with typed errors, caching, rate-limit handling, and labeled offline fixtures |

## Quick start (demo mode, fully offline, no credentials)

Requires: Python 3.12 and [uv](https://docs.astral.sh/uv/). Docker is optional
(see *Deployment* below).

```bash
cp .env.example .env
uv sync --locked --all-groups
uv run uvicorn app.main:get_app --factory --port 8000   # terminal 1: API
uv run streamlit run frontend/streamlit_app.py  # terminal 2: UI (optional)
```

The API indexes the knowledge base at startup when it is empty, so there is no
separate ingestion step here.

Then open http://127.0.0.1:8000/docs for the interactive API docs, or
http://localhost:8501 for the Streamlit UI.

Demo mode uses **deterministic fixtures** for the LLM, embeddings and external
data — clearly labeled as such everywhere in the UI and API responses.

### Example request

```bash
curl -s http://127.0.0.1:8000/api/v1/chat -H "Content-Type: application/json" -d '{
  "question": "I earn $8,000 after tax and spend $5,600 monthly. What remains?",
  "session_id": null,
  "profile_id": null
}'
```

Expected: a `ChatResponse` with `status: "success"`, a
`budget_summary` calculation whose `net_cash_flow` is `2400.00`, and
`agents_used: ["supervisor", "budget", "synthesis", "compliance"]`.

## Commands

| Task | Command |
|---|---|
| Install dependencies (locked) | `uv sync --locked --all-groups` |
| Run tests (offline) | `uv run pytest` |
| Lint | `uv run ruff check .` |
| Format check | `uv run ruff format --check .` |
| Type check | `uv run mypy app` |
| Coverage | `uv run pytest --cov=app --cov-report=term-missing` |
| Re-ingest the knowledge base (Compose) | `docker compose exec api python -m scripts.ingest_knowledge --manifest data/sources.yaml` |
| Run evaluation benchmark | `uv run python -m evaluation.run_evaluation` |
| Run held-out questions | `uv run python -m evaluation.run_evaluation --dataset evaluation/heldout.jsonl` |
| Build & launch all services | `docker compose up --build -d --wait` |
| Smoke test a running stack | `uv run python scripts/smoke_test.py` |

`make setup / test / lint / demo / ingest / evaluate` targets are also provided.

## Architecture

- **UI** (`frontend/streamlit_app.py`): Streamlit; calls the REST API only.
- **API** (`app/api/`): FastAPI + Pydantic v2, `/api/v1` routes, OpenAPI docs.
- **Orchestrator** (`app/workflows/`): LangGraph `StateGraph` with conditional
  edges, bounded steps, and per-session checkpoints.
- **Agents** (`app/agents/`): supervisor, budget, retirement, research,
  investment, debt & goals, synthesis, compliance — each with its own prompt,
  tools and typed outputs.
- **Tools** (`app/tools/`): pure Decimal financial calculators (no LLM math).
- **RAG** (`app/rag/`): allowlisted source manifest, chunker, embeddings,
  Qdrant vector store, retrieval with provenance.
- **Integrations** (`app/integrations/`): FRED / Alpha Vantage adapters +
  deterministic fixtures for offline demo.
- **Persistence** (`app/repositories/`): in-memory repositories (P0);
  PostgreSQL backend is a documented deferred item.

See `docs/architecture.md` for diagrams and `docs/decisions.md` for the
decision log.

## Configuration

Copy `.env.example` to `.env`. Key settings:

| Setting | Meaning |
|---|---|
| `APP_MODE` | `demo` (offline fixtures, default) or `live` (real providers; requires keys) |
| `LLM_PROVIDER` | `fixture` (deterministic) or `openai` |
| `EMBEDDING_PROVIDER` | `fixture` (deterministic hash embeddings) or `openai` |
| `QDRANT_URL` | empty = embedded in-process Qdrant; `http://localhost:6333` for the Compose service |
| `FRED_API_KEY` / `ALPHA_VANTAGE_API_KEY` | only used in live mode; free to obtain |
| `RATE_LIMIT_PER_MINUTE` | requests per client address per minute, default 60; 0 = off |
| `MAX_CONCURRENT_CHATS` | chats answered at once, default 4; 0 = off |
| `REPOSITORY_BACKEND` | `memory` (P0; PostgreSQL deferred) |

Demo/live mode is validated at startup: live mode never silently falls back to
fixtures, and demo mode never calls a paid service. Provider status is exposed
at `GET /api/v1/health/ready`.

## Live mode (optional, needs API keys)

1. Get a free FRED key at <https://fred.stlouisfed.org/docs/api/api_key.html>
   (and optionally Alpha Vantage at <https://www.alphavantage.co/support/#api-key>).
2. Set `APP_MODE=live`, `FRED_API_KEY=...`, and optionally
   `LLM_PROVIDER=openai` + `OPENAI_API_KEY` + `OPENAI_MODEL`, and
   `EMBEDDING_PROVIDER=openai` + `EMBEDDING_MODEL`.
3. Restart the API. Check `GET /api/v1/health/ready` to see which providers are
   live.

Live mode was tried with `gpt-4.1-mini` on 2026-12-23: five questions,
then the 30 held-out questions four times: 70.0% task success, 83.3% after fixes,
and 90.0% twice with OpenAI embeddings. The target is 90%, but these questions guided the
fixes, so expect less on new ones. See `BUILD_STATUS.md` for the causes and known
faults. FRED has passed its live test. Alpha Vantage has only been tested with
simulated responses.

For search by meaning, use `EMBEDDING_MODEL=text-embedding-3-small`. A model needs
a measured cut-off in `MIN_SCORES` (`app/rag/retriever.py`) before it can be used.

Each answered question makes about three billed model calls. Token counts are
logged per call and totalled at `GET /api/v1/health/ready`.

## Testing

```bash
uv run pytest                    # everything, offline, with embedded Qdrant
uv run pytest tests/unit         # or one group at a time
```

The suite needs no credentials or network access, and ignores `.env`.

Tests against the real providers are separate and only run when asked for:

```bash
uv run pytest tests/live -m live -rs
```

They read keys from `.env` and skip any provider without one. The OpenAI test
makes about three billed calls.

## Evaluation

Results with the rule-based fixture LLM, except where noted:

| Question set | Task success | Report |
|---|---|---|
| Main benchmark, 100 questions | 97.0% | `evaluation/results/report.md` |
| New questions, 30, first run | 66.7% | `evaluation/results/heldout_first_run.md` |
| Same 30 after fixing the misses and adding facts | 96.7% | `evaluation/results/report_heldout.md` |
| Same 30 with `gpt-4.1-mini` and live FRED data, first run | 70.0% | `evaluation/results/heldout_live_first_run.md` |
| The same live test after fixes | 83.3% | `evaluation/results/heldout_live_word_search.md` |
| The same live test with OpenAI embeddings | 90.0% | `evaluation/results/heldout_live_semantic_search.md` |
| The same live test after the answer repair fix | 90.0% | `evaluation/results/report_heldout_live.md` |

The first run on new questions is the fairest estimate for unfamiliar phrasing.
The first three rows describe the offline stand-in, not a real language model. The
evaluator stays in demo mode unless given `--live`, which makes about three
billed calls per question.

## Repository layout

```
app/            API, agents, workflows (LangGraph), tools, RAG, integrations
frontend/       Streamlit UI
scripts/        ingestion CLI, smoke tests
data/           source manifest, synthetic corpus, fixtures, sample CSV
evaluation/     benchmark, held-out set, reference calculator, runner
tests/          unit / integration / e2e / live (opt-in)
docs/           architecture, decisions, api, demo, security
```

## Known limitations

- Demo mode routes by rules, so unusual phrasing can be misread.
- Demo retrieval matches words, not meaning: a question about a "scam" misses the
  passage on "fraud".
- Profiles and sessions are held in memory and lost on restart.
- There is no authentication. Run it locally only.
- Content covers the United States and US dollars only.

See `docs/decisions.md` for deferred features and `docs/security.md` for security
gaps.

## License

MIT (project code). Knowledge-base documents in `data/documents/` are original
educational content written for this project, not official guidance; see
`data/sources.yaml` for the pages used to check specific facts.
