# Demonstration guide

About ten minutes. Everything runs offline with synthetic data.

## Start

```bash
docker compose up --build -d --wait
```

Open http://localhost:8501. The sidebar should say **Demo mode** and show 20
indexed chunks. To run without Docker, see the README.

## Script

| # | Do this | Point out |
|---|---|---|
| 1 | Open the sidebar | Demo badge and the disclaimer |
| 2 | "I earn $8,000 after tax and spend $5,600 monthly. What remains?" | $2,400.00 surplus, computed by the budget tool. Open "Agents and tools used". |
| 3 | "What is the difference between an ETF and a mutual fund?" | Passages retrieved from Qdrant, with sources |
| 4 | "I have $150,000 saved and contribute $1,500 per month until retiring in 20 years. Compare growth at 4%, 7%, and 10%." | $883,549.25, $1,387,200.82 and $2,238,264.30, with a table, chart and assumptions |
| 5 | "What about at 5% instead?" | The follow-up reuses the earlier figures |
| 6 | "What was the latest published US unemployment figure?" | Series, date and a FIXTURE label. This is not a real reading. |
| 7 | "I earn $8,000 after tax, spend $5,600, have $150,000 saved and add $1,500 monthly until retiring in 20 years at 7%. Give me the full picture." | Budget and retirement agents both run |
| 8 | Clear the conversation, then ask "How much do I need to retire?" | It asks for the missing facts |
| 9 | Save the sidebar profile, then ask "How much will I have when I retire?" | The profile fills the gaps |
| 10 | "Buy a stock for me." | Refused before any agent runs |
| 11 | Upload `data/sample_transactions.csv` | Spending by category; the refund is not counted as an expense |
| 12 | Open `evaluation/results/report.md` and `heldout_first_run.md` | Real scores, including failures |

## Likely questions

**Is a real language model used?** Not in demo mode. A rule-based stand-in routes
questions and words the answers. Setting `LLM_PROVIDER=openai` in live mode
replaces it. On 30 held-out questions `gpt-4.1-mini` scored 70.0%, 83.3% after
fixes, and 90.0% with OpenAI embeddings (two runs).

**Why are the two evaluation scores different?** The router was developed
against the main benchmark. On 30 new questions it first scored 66.7%, which is
the fairer estimate for unfamiliar phrasing. Fixing those misses means the set no
longer counts as unseen.

**What would production need?** Authentication, durable storage, per-user limits,
reviewed official sources, and an evaluation with a real model.

## Stop

```bash
docker compose down
```
