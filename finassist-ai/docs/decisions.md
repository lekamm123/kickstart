# Decisions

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
