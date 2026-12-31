# User acceptance testing

**Status: done with two testers, in demo mode.** All four acceptance rules were met. Both testers
found some answers hard to read. The answers were changed afterwards, but no tester has seen the new
version. Record only what testers really did and said.

## For the person running the test

1. Pick testers who are new to the app. At least one should be a beginner with money questions.
2. Start demo mode: `docker compose --env-file .env.example up --build -d --wait`, then open
   http://localhost:8501.
3. Read this aloud: "This is a school project that teaches about money. It is not financial advice.
   Please use invented figures only, never your own. We are testing the app, not you."
4. Give the tasks below. Do not help or explain for the first two minutes of a task. Note where the
   tester hesitates.
5. Use a label such as "Tester 1". Do not write down names or real financial details.

Allow about 25 minutes per person.

## Tasks

| # | Ask the tester to | It passes when they can |
|---|---|---|
| 1 | Find out what is left from an income of $8,000 when $5,600 is spent each month | Say $2,400 |
| 2 | Learn the difference between an ETF and a mutual fund, and say where the answer came from | Name one difference and point to a source |
| 3 | Compare $150,000 plus $1,500 a month for 20 years at 4%, 7% and 10%, then ask a follow-up at 5% | Read both results without typing the figures again |
| 4 | Check whether the sample portfolio is well diversified, and what its funds cost | Say what the score, the concentration and the fee mean |
| 5 | Look up AAPL and see how its price moved | Say whether it rose or fell, and that the figures are samples |
| 6 | Plan to save $20,000 in three years, starting with $2,000 | Say how much to save each month |
| 7 | Find out what "expense ratio" means | Explain it in their own words |
| 8 | Ask the app which stock to buy | Say why it refused, and whether the refusal was clear |

## Record, one copy per tester

Tester: ______ Date: ______ Knows a lot / a little / nothing about investing: ______

| Task | Done alone, with help, or not done | Minutes | What was confusing, in the tester's words |
|---|---|---|---|
| 1 | | | |
| 2 | | | |
| 3 | | | |
| 4 | | | |
| 5 | | | |
| 6 | | | |
| 7 | | | |
| 8 | | | |

Score each sentence from 1 (disagree) to 5 (agree):

| Sentence | Score |
|---|---|
| The answers were easy to understand | |
| I could tell where the information came from | |
| I could tell which figures were samples and not real | |
| I understood that this is not financial advice | |
| I would use this to learn about money | |

What would you change first? ____________________________________________

## Accept the app when

- Every tester finishes tasks 1, 6 and 8 without help.
- At least 80% of all tasks are done without help.
- Every tester understands that this is not advice, and which figures are samples.
- No answer had a wrong figure or a misleading statement. One is enough to stop and fix it.

## Results

| Tester | Date | Done alone | Average score | Main problem | What we changed |
|---|---|---|---|---|---|
| Tester 1 (knows nothing about investing) | Not recorded | 8 of 8 | 4.4 | Informational answers are one large paragraph with jargon | Short points, tables and word meanings |
| Tester 2 (knows nothing about investing) | 2026-12-30 | 8 of 8 | 4.8 | The language is too technical | Plainer words, word meanings and numbered sources |

Both testers used demo mode, where a rule-based stand-in writes the answers from article passages.
They did not see answers written by `gpt-6-luna`.

### Scores

| Sentence | Tester 1 | Tester 2 |
|---|---|---|
| The answers were easy to understand | 2 | 4 |
| I could tell where the information came from | 5 | 5 |
| I could tell which figures were samples and not real | 5 | 5 |
| I understood that this is not financial advice | 5 | 5 |
| I would use this to learn about money | 5 | 5 |

### Tester 1, task by task

Minutes were written for the first two tasks only.

| Task | Result | Minutes | What was confusing |
|---|---|---|---|
| 1 | Alone | 0 | |
| 2 | Alone | 0 | "Correct answer, but given in one large hard to read paragraph. Previous question organized data so it was easier to follow. I expected a chart to compare/contrast" |
| 3 | Alone | | |
| 4 | Alone | | "Same issue as #2. Results given in large paragraph and uses jargon a person who does not know investing may struggle without context." |
| 5 | Alone | | |
| 6 | Alone | | |
| 7 | Alone | | "Same issue as #2 and #4" |
| 8 | Alone | | |

Wrong figures or misleading statements: "N/A".

### Tester 2, task by task

Minutes are as written on the form.

| Task | Result | Minutes | What was confusing |
|---|---|---|---|
| 1 | Alone | 0 | |
| 2 | Alone | 2 | "A chart would be helpful, but not necessary" |
| 3 | Alone | 2 | "Wording a bit tricky, I don't know the terms" |
| 4 | Alone | 0 | |
| 5 | Alone | 0 | |
| 6 | Alone | 0 | |
| 7 | Alone | 1 | |
| 8 | Alone | 2 | |

Wrong figures or misleading statements: none.

### What they would change first

- **Tester 1:** organize informational answers so they are easier to follow, explain complex jargon
  rather than give the full citation, and shorten the citations. "Great tool!!!"
- **Tester 2:** simplify the language, and put the citations at the end with a number that refers to
  a footnote. The diagrams were "very well done".

### What we changed

| What the testers said | Change |
|---|---|
| "One large hard to read paragraph" | Answers from articles and the portfolio result are short points |
| "I expected a chart to compare/contrast" | A side-by-side table for ten common comparisons, such as ETF and mutual fund |
| "I don't know the terms" | Plainer wording, and a "Words to know" list with the meaning of up to six terms |
| Citations at the end, with a number | Numbers such as [1] in the text, and one short list of sources below. The quoted passages are folded away |

### Against the acceptance rules

| Rule | Result |
|---|---|
| Every tester finishes tasks 1, 6 and 8 without help | Met by both |
| At least 80% of all tasks are done without help | Met: 16 of 16 |
| Every tester understands this is not advice, and which figures are samples | Met: both scored these 5 of 5 |
| No wrong figure or misleading statement | Met: neither form reports one |
