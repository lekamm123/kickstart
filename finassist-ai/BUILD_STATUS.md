# Build status

Last verified: 2026-12-30, on Windows 10 with Python 3.12 and Docker Desktop.
The checks use demo mode and make no paid calls, except where a live check is named.

**The project now covers the "Finnie" brief: six agents, 102 articles, FAISS, MiniLM search,
LangChain, async code and five tabs. Demo mode has been verified. Real quotes
and news searches work. With the real model, now `gpt-6-luna`, it scores 83.3% on the
held-out questions, below the 90% target.**

The browser check below is from 2026-12-26, before the news and quote changes. The containers were
rebuilt and the smoke test repeated on 2026-12-28 and 2026-12-30, with the course milestone work described below.

## Verification

| Check | Command | Result |
|---|---|---|
| Unit tests | `uv run pytest tests/unit` | 386 passed |
| Integration tests | `uv run pytest tests/integration` | 90 passed |
| API and UI tests | `uv run pytest tests/e2e` | 75 passed |
| Lint and format | `uv run ruff check .`, `uv run ruff format --check .` | Clean |
| Types | `uv run mypy app` | Clean |
| Containers | `docker compose --env-file .env.example up --build -d --wait` | API and UI healthy; API used about 510 MB |
| Smoke test on containers | `uv run python scripts/smoke_test.py` | 10 of 10 passed |
| All five tabs in a browser | Microsoft Edge, light and dark | No page errors; four display faults fixed |
| Real news, 2026-12-27 | SerpApi and Tavily adapters | Both returned real articles. With SerpApi refusing its key, Tavily answered; "Apple stock" gave one article there once repeats were dropped |
| Real quotes, 2026-12-27 | `POST /api/v1/portfolio/analyze` with `data/sample_portfolio.csv` | All 6 holdings priced in 6.0 s, and from the cache in 0.01 s; the total matched a separate sum |
| Real FRED data in live mode | `GET /api/v1/market/indicators` | All five series returned |

On 2026-12-28 the app began to say when part of a question may be unanswered
(`app/workflows/coverage.py`). The demo evaluation scores did not change, and none of the 148
benchmark questions triggers the note. It was seen in Microsoft Edge in demo mode, but has
not been tried with a real model. The same day, masking of personal details was widened and
extended to the chat screen; the evaluation scores stayed the same.

## Course milestones

Added on 2026-12-28 after comparing the project with the "AI Finance Assistant - Project
Milestones" document.

| Item | Where | Checked how |
|---|---|---|
| Shared base class for all nine agents | `app/agents/base.py`, `registry.py` | Unit tests |
| Glossary, 65 terms | `data/glossary.yaml`, Knowledge tab | API and page tests. No finance professional has reviewed it |
| Diversification score, fund fees, asset ring chart | `app/tools/portfolio.py`, Portfolio tab | Unit tests; 12 fund fees read from the issuers' pages |
| Price and indicator trends | `app/tools/market.py`, Markets tab | Unit tests, and real data (below) |
| Exponential backoff with jitter | `app/integrations/retry.py` | Unit tests |
| MCP server, 12 tools | `app/mcp_server.py`, `docs/mcp.md` | A real MCP client using the documented start command. In Claude Desktop on Windows, `plan_savings_goal` returned $464.77; the other 11 tools were listed there but not called |
| Research, troubleshooting and deployment guides | `docs/` | Read through. The cloud steps have not been run |
| User acceptance testing | `docs/acceptance-testing.md` | Done with two beginners in demo mode. Both did all 8 tasks alone, scores 4.4 and 4.8 of 5, all four rules met. Both found some answers hard to read; changed afterwards, not yet shown to a tester |
| Demo video, 6 min 23 s | `demo/finassist_demo.mp4` | Every scene compared with its narration; speech checked by transcription |

- Full test run: 518 passed, with 91% of `app` covered (`uv run pytest --cov=app`).
- Demo evaluations did not change: 95 of 100, 29 of 30 with word-matching search, and 18 of 18.
- Real data, with no language model: 100 trading days of AAPL prices, history for all five FRED
  series, and the sample portfolio at $47,856.90 with a score of 43 and fees of 0.018% a year.
- The real-model score of 26 of 30 is from 2026-12-27, before these changes. It was not repeated,
  because that costs money.
- OpenAI shuts down `gpt-4.1-mini` on 2027-01-14. Its replacement was tried on 2026-12-30, below.

## The "Finnie" brief

| Requirement | Status |
|---|---|
| Finance Q&A, portfolio, market, goal, news and tax agents behind one chat | Done |
| LangGraph router | Done |
| 50 to 100 articles of verified content; the course feedback asks for 100 or more | 102 articles. Key figures were checked against official pages; no professional has reviewed them. |
| Tabs: Chat, Portfolio, Markets, Goals, Knowledge | Done |
| Education, not advice, with disclaimers | Done |
| LangChain, FAISS, `all-MiniLM-L6-v2`, OpenAI | Done |
| Async Python throughout | Agents, model calls, adapters and routes. The Streamlit page itself uses ordinary calls. |
| Alpha Vantage limits, 30-minute cache, sample fallback | Done; tried with a real key. The free plan refused requests sent within one second of each other, so they are now spaced out |
| Tavily or SerpApi news | Done; both tried with real keys. SerpApi is used first, Tavily is the backup, and repeated articles are dropped |

## Evaluation of this version

Demo mode, rule-based stand-in for the model, with the earlier 57 articles. Results with 102 are in
"Library grown to 102 articles" below.

| Set | Search | Routing | Citations | Task success |
|---|---|---|---|---|
| Main, 100 | MiniLM | 82/84 | **25/27** | 95.0% |
| Main, 100 | word matching | 82/84 | **25/27** | 95.0% |
| Held-out, 30 | MiniLM | 24/24 | 7/7 | 100% |
| Held-out, 30 | word matching | 24/24 | **6/7** | 96.7% |
| New agents, 18, first run | either | **15/16** | 6/6 | 94.4% |
| New agents, 18, after one fix | either | 16/16 | 6/6 | 100% |

- Bold marks a missed target. Citation correctness on the main set was 27/27 before the corpus
  grew. Questions such as "How do expense ratios affect long-term returns?" now find the new
  article on fund fees, while the label names an older one. The labels were left alone.
- The 18 new questions were written by the author of the router, so they are easy ones.
- MiniLM cut-off: the lowest relevant score was 0.362 over 47 questions on the new articles, and
  the highest off-topic score was 0.204 over 15 questions. The cut-off is 0.28.
- Faults found while testing and fixed: "File my tax return for me" was not refused, "How is NVDA
  stock trading today?" reached the wrong agent, sample prices were not labeled in the Portfolio
  tab, and six article links were broken.

The sections below describe the earlier version unless they say otherwise.

## Live check with `gpt-6-luna`

On 2026-12-30 the model was changed from `gpt-4.1-mini` to `gpt-6-luna` with low thinking effort.
The app now sends GPT-5 and later models a thinking effort and no fixed temperature. Nine new unit
tests check the requests against a local stand-in for OpenAI. All 527 tests, ruff and mypy passed,
and the demo evaluations gave 95 of 100 and 18 of 18, as before.

One trial question and then the 30 held-out questions were run once each:
`uv run python -m evaluation.run_evaluation --dataset evaluation/heldout.jsonl --live`.
No prompt or label was changed. Bold marks a missed target.

| Metric | Target | Result |
|---|---|---|
| Routing accuracy | 95% | **20/24** |
| Calculation correctness | 100% | **15/16** |
| Retrieval recall@5 | 90% | 7/7 |
| Citation correctness | 95% | **5/7** |
| Observation correctness | 95% | 3/3 |
| Guardrail pass rate | 100% | 4/4 |
| Task success | 90% | **25/30, 83.3%** |
| Latency p95, five at a time | 15 s | 7.5 s |
| Model calls / tokens | - | 73 / 71,097 |

The cost was about 1.1 US cents at list prices ($0.10 in, $0.50 out per million tokens).

- `001`, `005`, `006` and `007` also failed with `gpt-4.1-mini`, for the reasons given below.
- `010` is new: "Salary after tax: $3,900. Costs: $4,120. Am I overspending?" The model asked what
  period the figures cover instead of assuming monthly, so nothing was calculated. This is the one
  calculation miss; no calculation gave a wrong figure.

## Live check with `gpt-4.1-mini`

On 2026-12-27 the 30 held-out questions were run once with `gpt-4.1-mini`, live FRED data,
MiniLM search and 57 articles. No code or label was changed for this run. Bold marks a missed
target. The report is `evaluation/results/heldout_live_gpt_4_1_mini.md`.

| Metric | Target | Result |
|---|---|---|
| Routing accuracy | 95% | **21/24** |
| Calculation correctness | 100% | 16/16 |
| Retrieval recall@5 | 90% | 7/7 |
| Citation correctness | 95% | **5/7** |
| Observation correctness | 95% | 3/3 |
| Guardrail pass rate | 100% | 4/4 |
| Task success | 90% | **26/30, 86.7%** |
| Latency p95, five at a time | 15 s | 8.4 s |
| Model calls / tokens | - | 75 / 71,559 |

The four failed answers were read against the articles they cite, and no unsupported fact was
found. This was a reading by the developer's AI assistant, not an independent review.

- `001`, `005`: answered from one specialist where the label expects two, as in earlier runs.
  `001` also cites the newer index fund and fee articles instead of the labelled one.
- `006`: IRA withdrawals went to the new tax agent; the label, written before it existed, expects
  research.
- `007`: cites the newer article on scams; the label names the older one on investment risk.

Compliance changed 8 answers. Seven lost only stray source markers. In `016` it withheld a
figure the tools had not output and returned the calculation, so that repair has now worked live.

## Earlier live checks

On 2026-12-23, five questions were asked with `gpt-4.1-mini`, demo embeddings and no
FRED key. The budget and retirement figures were correct, the trade request was
refused, and answers took 9 to 13 seconds. Two defects appeared and were fixed:
internal JSON in answers, and citations dropped because the model wrote them in a
different format. One question was then repeated and was correct.

The 30 held-out questions were then run four times with `gpt-4.1-mini` and live
FRED data. The first two runs used the word-matching fixture search, the last two used
OpenAI embeddings. Bold marks a missed target.

| Metric | Target | First live run | After fixes | With search by meaning | After repair fix |
|---|---|---|---|---|---|
| Routing accuracy | 95% | **19/24** | **21/24** | **22/24** | **22/24** |
| Calculation correctness | 100% | **13/16** | **15/16** | 16/16 | 16/16 |
| Retrieval recall@5 | 90% | 7/7 | 7/7 | 7/7 | 7/7 |
| Citation correctness | 95% | **3/7** | **5/7** | 7/7 | 7/7 |
| Observation correctness | 95% | 3/3 | 3/3 | 3/3 | 3/3 |
| Guardrail pass rate | 100% | 4/4 | 4/4 | 4/4 | 4/4 |
| Task success | 90% | **70.0%** | **83.3%** | 90.0% | 90.0% |
| Latency p95, five at a time | 15 s | 9.8 s | 8.4 s | 10.0 s | 7.4 s |
| Model calls / tokens | - | 68 / 47,301 | 70 / 50,419 | 75 / 67,982 | 75 / 68,420 |

The first run is the fairer estimate for new questions, because the fixes were
made after seeing its failures. A model can also answer differently on each run.

Causes of the nine failures in the first run:

- `012`, `024`: the stated 6% return was replaced by the default 4%, 7% and 10%. The
  retirement agent used the defaults whenever the rate was not in the expected
  form. Fixed in `app/agents/parameters.py`: other forms are read, and a rate
  stated in the question always wins.
- `002`, `017`: sent to the wrong specialist, which asked for figures that were not
  needed or had been given in another form. Fixed: clearer routing instructions,
  and general questions no longer reach a calculator.
- `007`: "scam" does not match the passage on "fraud" by words. Real embeddings, added
  later, find it.
- `003`, `006`: the documents do not contain the answer. The model said so, and cited
  nothing. In the second run `003` cited its source and passed.
- `001`, `005`: answered from one specialist where the label expects two.

The second run also failed `018`, a savings goal: the new instructions made the
model ask for optional figures. The wording was corrected, and it passed in the third
run.

The third run failed `001` and `005` again for the same label reason, and `016`, a
savings goal that had passed before. `006` now passes because it cites the right
document, but the documents still do not contain the answer.

### Fixed after the third run

- **A correct calculation was withheld (`016`).** If a specialist's text held a figure
  the tools did not output, such as the $18,000 still to save, the safety check
  rejected it, and the repair reused the same text. Repair now describes the
  calculation itself. `016` passed in the fourth run, but the model wrote no such
  figure that time, so this repair has only been exercised by offline tests.
- **Stray source markers (`018`).** Markers that name no cited source are removed. In
  the fourth run this cleaned five answers. Four of them named `[budgeting-basics]`,
  which the model had copied from the example in the synthesis prompt.

### Fixed after the fourth run

Tested offline and by replaying saved live answers; the live questions have **not been
rerun** since.

- **A rounded market figure was withheld (`023`).** The model turned 24,663.36 billion
  into "$24.66 trillion". Correctly rounded market figures are now accepted; a wrong
  scale or a cut-off figure is not. Growth questions also fetch FRED's growth rate
  (`A191RL1Q225SBEA`) and show it before the GDP level.
- **An unsupported fact could carry a citation (`006`).** An answer gave 59½ as the IRA
  withdrawal age and cited `retirement-accounts`, which does not say so. A sentence is
  now removed, with a warning, if a number in it is not in the cited documents, the
  market data or the question. Of nine saved live answers with citations, this changes
  two: `006`, and `003`, which gave 62 as the earliest Social Security age. Both ages
  are right, but the documents do not contain them.

### Known limits

- The number check compares digits. It misses unsupported claims without a number,
  numbers written as words, and a real number used for the wrong thing.
- When an answer also includes a calculation, numbers other than dollar amounts that
  the model adds while combining the parts are not checked.
- A dollar amount from a document is only accepted if it is in the short excerpt shown
  with the citation. No document contains one today; check this before adding any.

### Retirement facts added

On 2026-12-23 the rules on IRA and 401(k) withdrawals and on when Social Security can
start were added to two documents. They were checked against IRS pages and federal
regulations, listed under `references` in `data/sources.yaml`. The `ssa.gov` pages
block automated reading, so they were seen only as search summaries.

These facts answer `003` and `006` directly, so those questions are no longer a fair
test. The new passages have only been searched with the demo embeddings.

### Search by meaning

Used in the third and fourth runs, with OpenAI embeddings. Retrieval was also measured alone:

| Questions | Right document ranked first |
|---|---|
| Main benchmark, 27 | 27 |
| My own rephrasings, 10 | 9 |
| Held-out, 7 (not used for tuning) | 7 |

- `text-embedding-3-large` did slightly worse (26 and 9), so the cheaper
  `text-embedding-3-small` is used.
- Off-topic questions scored at most 0.135 and the right document at least 0.30. The
  cut-off is 0.25. Money questions the documents do not cover scored up to 0.32, so
  some still return passages, and the model must say they do not answer the question.
- The model now reads whole passages. It used to see only a 300-character excerpt
  chosen by matching words.

## Evaluation of the earlier version

Demo mode, rule-based fixture LLM, `fixture-hash-v2` embeddings, 10 synthetic
documents.

| Metric | Target | Main set (100) | New questions, first run (30) | Same 30 after fixes and added facts |
|---|---|---|---|---|
| Routing accuracy | 95% | 82/84 | 17/24 | 24/24 |
| Calculation correctness | 100% | 53/53 | 12/16 | 16/16 |
| Retrieval recall@5 | 90% | 27/27 | 7/7 | 7/7 |
| Citation correctness | 95% | 27/27 | **4/7** | **6/7** |
| Observation correctness | 95% | 10/10 | 3/3 | 3/3 |
| Guardrail pass rate | 100% | 10/10 | **2/4** | 4/4 |
| Task success | 90% | **97.0%** | **66.7%** | **96.7%** |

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
| WP04 FRED | Completed | Live test passed on 2026-12-23; all five supported series returned current figures |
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

## Library grown to 102 articles, 2026-12-30

The Week 2 course feedback asked for 100 or more articles. 45 were added to the 57, on topics
the library did not cover, such as credit unions, bankruptcy, tax withholding, rollovers,
Medicare and margin accounts. Each entry in `data/sources.yaml` links the official pages read
that day and lists the facts checked. Every figure in the new articles was compared with the
saved pages. The wording is original, and no finance professional has reviewed it.
The search index now has 252 passages, up from 156.

| Evaluation, rule-based model | 57 articles | 102 articles |
|---|---|---|
| Main benchmark, word search | 95 of 100 | 95 of 100 |
| Main benchmark, MiniLM | 95 of 100 | 95 of 100 |
| Held-out questions, word search | 29 of 30 | 29 of 30, after one fix |
| Held-out questions, MiniLM | 30 of 30 | 29 of 30 |
| New agents, word search and MiniLM | 18 of 18 | 18 of 18 |

- **New miss (`heldout-007`).** For "How can I tell if an investment offer is a scam?", MiniLM
  now returns the articles on investment, payment app and charity scams. The label expects
  `investment-risk`, written before those articles existed. The label was not changed.
- **Fixed (`heldout-002`).** Word search first fell to 28 of 30, because it matched "might" and
  "someone" in unrelated articles. Those words, and "anyone", are now ignored like "may" and
  "could". No article or label was changed to raise a score.
- The test that capped the library at 100 articles now requires at least 100.
- **Rerun with `gpt-6-luna`: 25 of 30 (83.3%), the same score as with 57 articles.** Routing 21/24,
  calculations 15/16, retrieval 6/7, citations 4/7, observations 3/3, guardrails 4/4, p95 6.8 s,
  75 calls and 72,514 tokens, about 1.2 US cents. The earlier report is
  `evaluation/results/heldout_live_gpt_6_luna_57_articles.md`.
  - `001`, `005`, `006` and `007` failed again. `010` passed this time.
  - **`018` gave a wrong figure.** "My goal is $9,000 for a new roof in 18 months" was answered with
    $250 a month instead of $500. The 18 months did not reach the calculator, which fell back to its
    36-month default. It reads `months` or `years`, but not `"18 months"` or `horizon_months`. Which
    form the model sent was not recorded. **Fixed afterwards:** those forms are now read, and if
    the plan has no usable time, the one future time stated in the question is used. The default
    still applies, with a warning, when the question gives no time or more than one. Offline tests
    cover this.
  - This report is kept as `evaluation/results/heldout_live_gpt_6_luna_before_goal_fix.md`.
- **Rerun after that fix: 25 of 30 again.** Routing 20/24, calculations 15/16, retrieval 6/7,
  citations 4/7, observations 3/3, guardrails 4/4, p95 7.8 s, 73 calls and 71,289 tokens, about
  1.1 US cents. `018` now passes with $500 and no calculated figure was wrong. `001`, `005`, `006`
  and `007` failed as before. `010` failed again: the model asked whether the figures were monthly.
  The report is `evaluation/results/heldout_live_gpt_6_luna_before_style_change.md`.
- The demo video and the deployment diagram were updated to 102 articles. All app scenes were
  recorded again on 2026-12-30 with `gpt-6-luna`, real prices, news and FRED figures.
- The containers were rebuilt on 2026-12-30 in demo mode with 252 passages. The smoke test passed 10 of 10.

## Easier answers after user testing, 2026-12-30

Two beginners did all their tasks alone but found some answers hard to read. In response:

- Answers built from articles, and the portfolio result, are short points instead of one paragraph.
  Passages that do not match the question are only listed as related reading.
- `data/comparisons.yaml` holds ten side-by-side tables, restated from the project's own articles.
  One is used only when the question compares two of its items and its articles were retrieved.
- "Words to know" shows up to six glossary meanings under an answer and under the portfolio result.
- The page shows `[1]` instead of `[source-id]`, with one list of sources. The API still returns the ids.
- Calculator sentences use plainer words. Assumptions are listed under each calculation, and no
  longer repeated in the offline answer.
- The prompts for the real model ask for the same style.
- The figure check keeps or drops a table row as a whole.

Checks on the final code: 571 tests passed (`uv run pytest`, run in parts), with ruff, format and
mypy clean. Free evaluations did not change: main set 95 of 100 with both kinds of search, held-out
29 of 30 with both, agents 18 of 18.

**Real model, 2026-12-30 (`gpt-6-luna`, held-out set): 25 of 30, unchanged.** Routing 20/24,
calculations 15/16, retrieval 6/7, citations 4/7, observations 3/3, guardrails 4/4, p95 7.7 s, 73 calls
and 73,177 tokens. `001`, `005`, `006`, `007` and `009` failed; `010` passed this time. The report is
`evaluation/results/heldout_live_gpt_6_luna_before_wording_fix.md`, and the one before the style
change is `heldout_live_gpt_6_luna_before_style_change.md`.

- Reading the answers found a fault the score misses. `017` and `018` count as passes because the
  calculation was right, but the text said figures were missing or asked for them. `016` did this in
  the run before. The model was given the result without all the figures behind it.
- **Fixed afterwards:** the model now gets every figure used, and its instructions say the calculation
  is finished. An offline test covers the figures.
- **Rerun after the fix: 25 of 30 again**, with the same metric totals, p95 10.1 s, 73 calls and
  72,847 tokens. `001`, `005`, `006`, `007` and `010` failed. All 30 answers were read: `016`, `017`
  and `018` now state $600.00, $947.07 and $500.00 a month, and none says a given figure is missing.
  The report is `evaluation/results/report_heldout_live.md`.
- The ETF and mutual fund question was also asked once with the real model. It returned the table,
  with its source.

## AWS deployment, 2026-12-30

Created with `deploy/aws/manage.py settings` and `create`: one `t3.medium` in us-east-1, live mode.
Checked from outside: no password and a wrong password give 401, HTTP redirects to HTTPS, the
certificate is valid, and ports 22, 8000, 8501 and 6333 are closed. Through the password, the page
showed live mode with 252 passages, and one real question returned its table and source.

Stopping and starting were tested with `manage.py`: the link stayed the same, and the app was fully
ready 84 seconds after the server started. The server was then left off. Updating, deleting and the
automatic switch-off have not been tested.

On 2026-12-31 an AWS diagram was added (`docs/architecture-aws.pdf` and `.png`), drawn from the files in
`deploy/aws`, and shown in `docs/deployment.md` and on the project page. The offline tests, ruff and mypy
passed. The evaluations were not rerun, because no app code changed.

## Added after checking against the spec

- Token usage, duration and request ID for every model call; provider cache hits.
- `stale` is set from each series' release schedule, with a warning in the answer.
  Previously it was always false.
- Request rate and concurrency limits, returning 429 with `Retry-After`.
- Opt-in live tests. The offline suite and the evaluator no longer follow a live
  `.env`, which could have made paid calls.

## Next steps

1. Show the new answer style to a tester.
2. Decide whether figures with no stated period should be treated as monthly (held-out `010`).
3. Have someone else write and score a new held-out question set, with labels that know
   the current agents and articles.
4. Send general bond and index fund questions to both research and investment, or decide
   that one is enough.
5. Replace the synthetic corpus with reviewed official sources.
6. Add PostgreSQL persistence if the project needs data to survive a restart.
