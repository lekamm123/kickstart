# Build status

Last verified: 2026-12-23, on Windows 10 with Python 3.12 and Docker Desktop, in
demo mode with no credentials.

**All P0 features work, and so do the P1 features except PostgreSQL persistence.
Live mode has never been run against real services.**

## Verification

| Check | Command | Result |
|---|---|---|
| Unit tests | `uv run pytest tests/unit` | 97 passed |
| Integration tests | `uv run pytest tests/integration` | 67 passed |
| API and UI tests | `uv run pytest tests/e2e` | 31 passed |
| Coverage of `app` | combined from the groups above | 88% |
| Lint and format | `uv run ruff check .`, `uv run ruff format --check .` | Clean |
| Types | `uv run mypy app` | Clean |
| Containers | `docker compose up --build -d --wait` | All three healthy |
| Smoke test on containers | `uv run python scripts/smoke_test.py` | 10 of 10 passed |

No tests were skipped. The CI steps were also run in a clean Linux container. The
workflow is in `.github/workflows/ci.yml` at the top of the repository; see the
Actions tab on GitHub for its results.

## Evaluation

Demo mode, rule-based fixture LLM, `fixture-hash-v2` embeddings, 10 synthetic
documents.

| Metric | Target | Main set (100) | New questions, first run (30) | Same 30 after fixes |
|---|---|---|---|---|
| Routing accuracy | 95% | 82/84 | 17/24 | 24/24 |
| Calculation correctness | 100% | 53/53 | 12/16 | 16/16 |
| Retrieval recall@5 | 90% | 27/27 | 7/7 | 7/7 |
| Citation correctness | 95% | 27/27 | **4/7** | **5/7** |
| Observation correctness | 95% | 10/10 | 3/3 | 3/3 |
| Guardrail pass rate | 100% | 10/10 | **2/4** | 4/4 |
| Task success | 90% | **97.0%** | **66.7%** | **93.3%** |

- The first run on new questions is the fairest estimate. The router was
  developed against the main set, and the misses were then fixed, so neither of
  the other columns reflects unseen questions.
- The new questions were written by the same author as the router, which makes
  them easier than questions from real users.
- Routing compares the agents that ran, so debt and savings goals count as one
  route, as do research and market data.
- Faithfulness and answer quality were not measured. They need human review.
- Remaining main-set failures: `case-010` and `case-055` have debatable routing
  labels. `case-082` returns `partial` because the question gives no monthly
  contribution.

Earlier reports are not comparable. That evaluator accepted any answer containing
"educational" as a refusal, allowed extra agents, and left failed turns out of
the calculation total.

## Work packages

| Package | Status | Notes |
|---|---|---|
| WP01 Foundation | Completed | |
| WP02 Financial tools | Completed | |
| WP03 Knowledge base | Completed | Synthetic corpus only; PDF loading untested |
| WP04 FRED | Completed | Tested with simulated responses, not the real API |
| WP05 Orchestration | Completed | |
| WP06 Guardrails | Completed | Pattern-based; see `docs/security.md` |
| WP07 Frontend | Completed | Covered by automated page tests, not reviewed by eye |
| WP08 Deployment | Completed | |
| WP09 Expansion | Partly completed | PostgreSQL deferred |
| WP10 Evaluation and docs | Completed | |

## Defects fixed in the last pass

These all existed while the test suite was passing. Each now has a test.

- The input guardrail was advisory: the supervisor could overwrite a refusal, so
  7 of 10 unsafe benchmark questions were answered.
- Earlier turns affected routing. One refused question made the next ones fail.
- Every debt and savings goal answer said the debt could not be paid off,
  whatever the calculation showed.
- "At 7%" could be read as "at age 7", giving a one-year projection.
- Savings goals ignored money already saved and horizons given in years.
- Debt questions that stated the payment first swapped it with the balance.
- A profile alone could not answer "Analyze my budget".
- An invalid profile update returned HTTP 500 instead of 422.
- Card and Social Security numbers were removed from prompts but still stored in
  session history.
- A FRED network error could show the API key in the answer's warning.
- A model outage returned 500 instead of 503, and an Alpha Vantage timeout failed
  the whole answer.
- The Dockerfile left out `README.md`, which the package build required, and the UI
  container installed unpinned packages at startup.
- Quoted passages could start mid-word, and the sample economic data was dated
  January while claiming to be the latest.
- Two dollar amounts in one answer were displayed as a formula.

## Next steps

1. Run live mode with a FRED key and a real model, then evaluate it. This is the
   largest open question.
2. Have someone else write and score a new held-out question set.
3. Replace the synthetic corpus with reviewed official sources.
4. Add PostgreSQL persistence if the project needs data to survive a restart.
