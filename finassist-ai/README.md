# FinAssist AI

**[Project page and 6-minute demo video](https://lekamm123.github.io/kickstart/)**

A multi-agent personal finance **education** assistant built as a capstone project.
It interprets user questions, retrieves financial education material (RAG),
analyzes portfolios, looks up quotes, economic data and news, runs deterministic
financial calculations, and produces personalized, source-grounded explanations.

> **Disclaimer:** FinAssist AI is an educational demonstration, not a financial
> advisor. It does not execute trades, recommend specific securities, or replace
> a licensed financial professional. All demo profiles and data are synthetic.

## The six agents

One chat box serves all of them. A LangGraph supervisor picks the agents a question needs.

| Agent | Handles | Code |
|---|---|---|
| Finance Q&A | Concepts such as compound interest, or ETFs versus mutual funds | `research.py`, `investment.py` |
| Portfolio analysis | Diversification, concentration and risk of uploaded holdings | `portfolio.py` |
| Market analysis | Stock and fund quotes, and what the numbers mean | `market.py` |
| Goal planning | Monthly saving for a target, and debt payoff | `debt_goals.py` |
| News synthesizer | Recent financial news with links | `news.py` |
| Tax education | 401(k), IRA and Roth accounts, capital gains. Never tax advice. | `tax.py` |

Budget and retirement projection agents are included too. Every answer ends with a disclaimer.
The web page has five tabs:

- **Chat:** all the agents, with follow-up questions
- **Portfolio:** value, asset mix, diversification score, risk level and fund fees, with charts
- **Markets:** quotes, price trends, economic indicators with charts, and news
- **Goals:** monthly saving for a target, and spending by category
- **Knowledge:** 102 articles and a 65-term glossary

An [MCP server](docs/mcp.md) offers the same tools to Claude Desktop.

## The three core capstone requirements

| Requirement | Implementation |
|---|---|
| Multi-agent architecture (LangGraph) | `app/workflows/graph.py` — a real `StateGraph`: supervisor routes to nine specialists, which share the `BaseAgent` class, then synthesis and compliance nodes |
| RAG with a vector database (FAISS) | `app/rag/` — 102 articles, overlapping chunks, `all-MiniLM-L6-v2` embeddings, FAISS index, citation-grounded retrieval. Qdrant is an option. |
| External API integration | `app/integrations/` — FRED, Alpha Vantage, and Tavily or SerpApi adapters with typed errors, caching, rate-limit handling, and labeled offline fixtures |

## Quick start (demo mode, no credentials)

Requires: Python 3.12 and [uv](https://docs.astral.sh/uv/). Docker is optional
(see [docs/deployment.md](docs/deployment.md)).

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

The first start downloads the search model (about 90 MB). Later starts work offline.

Demo mode uses **deterministic fixtures** for the LLM and external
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
| Run evaluation benchmark | `uv run python -m evaluation.run_evaluation` |
| Run held-out questions | `uv run python -m evaluation.run_evaluation --dataset evaluation/heldout.jsonl` |
| Score the new agents | `uv run python -m evaluation.run_evaluation --dataset evaluation/agents.jsonl --minilm` |
| Build & launch all services | `docker compose up --build -d --wait` (uses `.env`, so live mode there means paid calls) |
| The same, always in demo mode | `docker compose --env-file .env.example up --build -d --wait` |
| Smoke test a running stack | `uv run python scripts/smoke_test.py` |
| Start the MCP server (Claude Desktop does this itself) | `uv run python -m app.mcp_server` |

`make setup / test / lint / demo / ingest / evaluate` targets are also provided.

## Architecture

- **UI** (`frontend/streamlit_app.py`): Streamlit; calls the REST API only.
- **API** (`app/api/`): FastAPI + Pydantic v2, `/api/v1` routes, OpenAPI docs.
- **Orchestrator** (`app/workflows/`): LangGraph `StateGraph` with conditional
  edges, bounded steps, and per-session checkpoints.
- **Agents** (`app/agents/`): supervisor, nine specialists built on one base class, synthesis and
  compliance, each with its own prompt, tools and typed outputs.
- **Tools** (`app/tools/`): pure Decimal financial calculators (no LLM math).
- **RAG** (`app/rag/`): allowlisted source manifest, chunker, embeddings,
  FAISS index (or Qdrant), retrieval with provenance.
- **Integrations** (`app/integrations/`): async FRED, Alpha Vantage, Tavily and
  SerpApi adapters with exponential backoff, plus labeled sample data.
- **MCP server** (`app/mcp_server.py`): the API's functions as tools for AI assistants.
- **Persistence** (`app/repositories/`): in-memory repositories (P0);
  PostgreSQL backend is a documented deferred item.

## Documentation

| Read | For |
|---|---|
| [docs/architecture.md](docs/architecture.md) | Diagrams and how a question flows |
| [docs/api.md](docs/api.md) | Every route, with examples |
| [docs/demo.md](docs/demo.md) | A 15-minute walk through the app |
| [docs/troubleshooting.md](docs/troubleshooting.md) | What to do when something fails |
| [docs/research.md](docs/research.md) | Existing products, and LangChain, LangGraph and CrewAI compared |
| [docs/decisions.md](docs/decisions.md) | Technology choices, and what was left out |
| [docs/mcp.md](docs/mcp.md) | Use FinAssist from Claude Desktop |
| [docs/deployment.md](docs/deployment.md) | Docker, a cloud server or Cloud Run |
| [docs/acceptance-testing.md](docs/acceptance-testing.md) | The form for trying the app with real people |
| [docs/security.md](docs/security.md) | Controls and known gaps |

## Configuration

Copy `.env.example` to `.env`. Key settings:

| Setting | Meaning |
|---|---|
| `APP_MODE` | `demo` (offline fixtures, default) or `live` (real providers; requires keys) |
| `LLM_PROVIDER` | `fixture` (deterministic) or `openai` |
| `EMBEDDING_PROVIDER` | `sentence-transformers` (free, local `all-MiniLM-L6-v2`), `fixture` (word matching, for tests) or `openai` |
| `VECTOR_STORE` | `faiss` (default) or `qdrant`. Qdrant runs in-process unless `QDRANT_URL` is set. |
| `FRED_API_KEY` / `ALPHA_VANTAGE_API_KEY` | only used in live mode; free to obtain |
| `TAVILY_API_KEY` or `SERPAPI_API_KEY` | news search in live mode; with both, SerpApi is used first and Tavily is the backup |
| `MOCK_DATA_FALLBACK` | `true` = show sample quotes and news, with a warning, when a service fails |
| `EXTERNAL_CACHE_TTL_SECONDS` | how long quotes, news and indicators are kept, default 1800 (30 minutes) |
| `RATE_LIMIT_PER_MINUTE` | requests per client address per minute, default 60; 0 = off |
| `MAX_CONCURRENT_CHATS` | chats answered at once, default 4; 0 = off |
| `REPOSITORY_BACKEND` | `memory` (P0; PostgreSQL deferred) |

Demo/live mode is validated at startup: live mode never silently falls back to
fixtures (sample quotes and news always carry a warning), and demo mode never calls a paid service. Provider status is exposed
at `GET /api/v1/health/ready`.

## Live mode (optional, needs API keys)

1. Get a free FRED key at <https://fred.stlouisfed.org/docs/api/api_key.html>
   Also optional: Alpha Vantage at <https://www.alphavantage.co/support/#api-key>, and
   Tavily at <https://tavily.com> or SerpApi at <https://serpapi.com> for news.
2. Set `APP_MODE=live`, `FRED_API_KEY=...`, and optionally
   `LLM_PROVIDER=openai` + `OPENAI_API_KEY` + `OPENAI_MODEL`. Search can stay on the
   free local model.
3. Restart the API. Check `GET /api/v1/health/ready` to see which providers are
   live.

> **Use `OPENAI_MODEL=gpt-6-luna` with `OPENAI_REASONING_EFFORT=low`.** It scored 83.3% (25 of 30) on
> 2026-12-30, with 57 articles and again with 102, below the 90% target. One savings goal got
> a wrong monthly amount; that was fixed, and a further run scored the same with every calculated
> figure right. OpenAI shuts down the earlier model, `gpt-4.1-mini`, on 14 January 2027. See [docs/decisions.md](docs/decisions.md#language-model).

The earlier model, `gpt-4.1-mini`, was first tried on 2026-12-23: five questions,
then the 30 held-out questions four times: 70.0% task success, 83.3% after fixes,
and 90.0% twice with OpenAI embeddings. The target is 90%, but these questions guided the
fixes, so expect less on new ones. **With the new agents, 57 articles and
MiniLM search, it scored 86.7% (26 of 30) on 2026-12-27, below the target.** Every calculation was
correct and every unsafe request was refused. Two misses are
questions answered by one specialist where the label expects two; the other two come from labels
written before the new agents and articles. See `BUILD_STATUS.md`. FRED has passed its live
test, and Alpha Vantage quotes and SerpApi and Tavily searches work with real keys.

The free Alpha Vantage plan allows 25 requests a day and one a second. The app spaces
its requests out, keeps quotes for 30 minutes, and stops at the daily limit, so a new
portfolio takes about a second per holding. A search model needs
a measured cut-off in `MIN_SCORES` (`app/rag/retriever.py`) before it can be used.

Each answered question makes about three billed model calls. Token counts are
logged per call and totalled at `GET /api/v1/health/ready`.

## Testing

```bash
uv run pytest                    # everything, offline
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
| Main benchmark, 100 questions, MiniLM search | 95.0% | `evaluation/results/report_minilm.md` |
| Main benchmark, word-matching search | 95.0% | `evaluation/results/report.md` |
| New agents, 18 questions, MiniLM search, first run | 94.4% | see `BUILD_STATUS.md` |
| Same 18 after fixing the one miss | 100% | `evaluation/results/report_agents_minilm.md` |
| 30 held-out questions, MiniLM search | 96.7% (100% before the library grew to 102 articles) | `evaluation/results/report_heldout_minilm.md` |
| 30 held-out questions, first run | 66.7% | `evaluation/results/heldout_first_run.md` |
| Same 30 after fixing the misses and adding facts | 96.7% | `evaluation/results/report_heldout.md` |
| Same 30 with `gpt-4.1-mini` and live FRED data, first run | 70.0% | `evaluation/results/heldout_live_first_run.md` |
| The same live test after fixes | 83.3% | `evaluation/results/heldout_live_word_search.md` |
| The same live test with OpenAI embeddings | 90.0% | `evaluation/results/heldout_live_semantic_search.md` |
| The same live test after the answer repair fix | 90.0% | `evaluation/results/heldout_live_after_repair_fix.md` |
| The same live test with the new agents, 57 articles and MiniLM search | 86.7% | `evaluation/results/heldout_live_gpt_4_1_mini.md` |
| The same live test with `gpt-6-luna`, still with 57 articles | 83.3% | `evaluation/results/heldout_live_gpt_6_luna_57_articles.md` |
| The same live test with 102 articles, before the savings-goal fix | 83.3% | `evaluation/results/heldout_live_gpt_6_luna_before_goal_fix.md` |
| With that fix, before the easier answer style | 83.3% | `evaluation/results/heldout_live_gpt_6_luna_before_style_change.md` |
| The current version: `gpt-6-luna`, 102 articles and the easier answer style | 83.3% | `evaluation/results/report_heldout_live.md` |

The first run on new questions is the fairest estimate for unfamiliar phrasing.
The rows without a model name describe the offline stand-in, not a real language model. The
evaluator stays in demo mode unless given `--live`, which makes about three
billed calls per question.

## Repository layout

```
app/            API, agents, workflows (LangGraph), tools, RAG, integrations
frontend/       Streamlit UI
scripts/        ingestion CLI, smoke tests
data/           source manifest, articles, glossary, fixtures, sample CSVs
evaluation/     benchmarks, held-out set, reference calculator, runner
tests/          unit / integration / e2e / live (opt-in)
deploy/         Cloud Run service definition
docs/           see the list above
```

## Known limitations

- Demo mode routes by rules, so unusual phrasing can be misread.
- A question covering several topics may be answered only in part. The app names the parts it
  recognizes as unanswered, but can miss some, so ask about one topic at a time.
- The knowledge articles were written for this project. Key figures were checked against
  official pages, but no finance professional has reviewed them.
- Portfolio risk labels are simple teaching rules. Only about 30 common tickers are
  recognized; others are reported as unclassified. Their fund fees were checked on 2026-12-28.
- No one outside the project has tried the app yet, and the cloud steps have not been run.
- In Claude Desktop itself, only one of the 12 MCP tools has been called. A test client calls them all.
- `demo/finassist_demo.mp4` (6 minutes, with captions) shows chat with `gpt-6-luna`, recorded on
  2026-12-30 with waiting time cut. The other tabs were recorded on 2026-12-28 with real prices,
  news and economic figures; they do not use a language model.
- Profiles and sessions are held in memory and lost on restart.
- There is no authentication. Run it locally only.
- Content covers the United States and US dollars only.

See `docs/decisions.md` for deferred features and `docs/security.md` for security
gaps.

## License

MIT (project code). Knowledge-base documents in `data/documents/` are original
educational content written for this project, not official guidance; see
`data/sources.yaml` for the pages used to check specific facts.
