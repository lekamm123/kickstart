# Decisions

## Technology choices

The course allows other tools if the choice is explained. [research.md](research.md) compares the
agent frameworks and existing products.

| Part | Choice | Why, and what else was possible |
|---|---|---|
| Workflow | LangGraph | The order of steps and the limits are written in code and can be tested. CrewAI lets a manager model decide more. |
| Model connection | LangChain | One interface, so another model is a settings change plus testing |
| Vector search | FAISS | Fast and free for 252 chunks, with no server. Qdrant is ready behind the same interface; Pinecone and similar services need an account. |
| Embeddings | `all-MiniLM-L6-v2` | Free, runs on the computer, and measured on this project's questions |
| API | FastAPI | Async, checks input with Pydantic and documents itself. The course does not ask for a separate API; it lets the web page, the tests and the MCP server share one set of checks. |
| Web page | Streamlit | Suggested by the course. Forms, tables and charts in Python alone. |
| Prices | Alpha Vantage | An official API with a free key. `yfinance` needs no key, but it is an unofficial reader of Yahoo pages. |
| Economic figures | FRED | Official source, free, with dates and units |
| News | SerpApi, with Tavily as backup | Two free plans, so one can run out |
| Data for MCP clients | Official MCP Python SDK | Works with Claude Desktop |

### Language model

The course suggests Gemini 2.0 Flash. This project uses OpenAI's `gpt-6-luna`.

- Google shut down `gemini-2.0-flash` on 1 June 2026, before live mode was built in December
  ([Google's list](https://ai.google.dev/gemini-api/docs/deprecations)), so it could not be used.
- An OpenAI key was already set up, and the project first used `gpt-4.1-mini`. OpenAI
  [shuts that model down on 14 January 2027](https://developers.openai.com/api/docs/deprecations)
  and names `gpt-6-luna` as the replacement.
- `gpt-6-luna` is the cheapest GPT-6 model. The app's own code does the calculations, so the
  model only picks agents and words the answers. The newest model, `gpt-6.3-astra`, costs
  80 times as much per token and was not tried.

| 30 held-out questions, run once each | `gpt-4.1-mini`, 2026-12-27 | `gpt-6-luna`, 2026-12-30 |
|---|---|---|
| Passed (target 27) | 26 | 25 |
| Latency p95 | 8.4 s | 7.5 s |

Two more `gpt-6-luna` runs that day, with 102 articles, also passed 25, with a p95 of 6.8 and 7.8 s.
After the easier answer style was added, two more passed 25, with a p95 of 7.7 and 10.1 s.
One question apart, in one run each, is too small a gap to call either model better. GPT-6 models
think before answering, so the app sends them a thinking effort (`OPENAI_REASONING_EFFORT`, tested
at `low`) and no fixed temperature.

## Made

| Decision | Reason |
|---|---|
| LangGraph with sequential dispatch | Predictable cost and simple state merging. A plan has at most four specialists. |
| Fixture LLM instead of a mocked response | The full graph, retrieval and guardrails run offline, so tests exercise the real pipeline. |
| Fixture router in its own module | It reads only the question. Matching the whole prompt let an earlier turn change how the next was routed. |
| Input guardrail ends the turn | It used to be advisory, and the supervisor could overwrite it. |
| Prompt-injection attempts are refused | They were previously flagged and answered. Refusing is simpler to reason about and matches the benchmark labels. |
| Lexical fixture embeddings (`fixture-hash-v2`) | Deterministic and offline. Version 2 drops stopwords and adds word pairs, because common words dominated version 1. |
| Benchmark answers from a separate simulator | `evaluation/reference.py` shares no code with the app, so a formula bug cannot hide in both. |
| Benchmark labels left alone when debatable | Three remaining failures are arguably label problems. Editing labels to pass would make the score meaningless. |
| One Docker image for API and UI | Both use the lockfile. The UI previously installed unpinned packages at startup. |
| `text-embedding-3-small` for live search | As accurate as the large model on this corpus, and cheaper. A model without a measured cut-off is refused, because a wrong one hides or invents relevance. |
| FAISS as the default vector store | The brief asks for it. The index is rebuilt at startup, which takes seconds, so nothing is stored on disk. Qdrant remains an option behind the same interface. |
| `all-MiniLM-L6-v2` for search | Free, local and requested by the brief. It reads 256 tokens, so its passages are about 180 tokens. |
| Tests use word-matching embeddings | They need no download and never vary. MiniLM is measured with `--minilm`. |
| Sample quotes and news in live mode | The brief asks for a fallback, and 25 free requests a day run out quickly. Each sample carries a warning. FRED has no fallback. |
| The adapter counts its own requests | A refused request can still count against the free plan. |
| One base class for all specialists | Timing, logging, search, wording and error handling are written once. An unexpected error in one specialist no longer loses the others' answers. |
| Specialists are listed in one registry | The graph is built from the list, so a new agent needs no change to the workflow. |
| Waits double between retries | A short outage is ridden out: 0.5, 1, then 2 seconds, plus a little randomness. FRED gets two retries. Alpha Vantage and news get one, because each request uses up a plan. Refused requests get none. |
| The diversification score is a fixed rule | Up to 60 points for not depending on one company and up to 40 for spreading over kinds of assets. It is a teaching aid, explained beside the result, and left out when a holding is not recognized. |
| Fund fees are a dated list | Taken from fund companies' own pages and filings on 2026-12-28. No free service supplies them. An unknown fee is left out, never counted as zero. |
| Price charts load only on request | Each uses one of 25 daily requests. FRED charts have no such limit. |
| The MCP server calls the API | Same checks, masking and request counts as the web page, and no keys in Claude Desktop. |
| Holdings travel with each question | Nothing about a portfolio is stored on the server. |
| Portfolio risk labels are fixed rules | They are explained in the result. A model does not judge risk. |
| Staleness based on each series' release schedule | FRED dates figures by the start of the period, so one fixed age would flag current GDP or miss old daily yields. |
| Sentences with unsupported numbers are removed, not the whole answer | The model sometimes adds facts from memory beside a real citation. The rest of the answer is still useful. |
| Paid providers need an explicit choice | Tests ignore `.env`; live tests need `-m live` and the evaluator needs `--live`. |

## Deferred

| Item | Spec ID | Status |
|---|---|---|
| PostgreSQL persistence and migrations | FR-14 (P1) | Not built. Profiles and sessions are lost on restart. |
| Hybrid retrieval and reranking | FR-16 (P2) | Not built. |
| Local model provider | FR-17 (P2) | `OPENAI_BASE_URL` accepts a compatible server, but this is untested. |
| Advanced dashboards | FR-18 (P2) | Only scenario comparison and spending by category. |
| LangSmith tracing | FR-15 | Settings are reserved and have no effect. Structured logs are used. |
| PDF ingestion | Section 7 | The loader supports it if `pymupdf` is installed; it is not a dependency and is untested. |
| Official source documents | Section 7 | Candidates are listed in `data/sources.yaml`. Reuse terms must be checked first. |
