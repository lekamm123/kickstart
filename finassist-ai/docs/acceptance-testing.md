# User acceptance testing

**Status: not done yet.** The form is ready. Two or three people who did not build the app should
fill it in. Record only what they really did and said.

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
| | | | | | |
