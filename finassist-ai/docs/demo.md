# Demonstration guide

About fifteen minutes. Everything uses synthetic data. Building the image needs the internet.

## Start

```bash
docker compose --env-file .env.example up --build -d --wait   # demo mode, whatever .env says
```

Open http://localhost:8501. The sidebar should say **Demo mode** and show 252
indexed chunks. To run without Docker, see the README.

## Script

| # | Do this | Point out |
|---|---|---|
| 1 | Open the sidebar | Demo badge and the disclaimer |
| 2 | "I earn $8,000 after tax and spend $5,600 monthly. What remains?" | $2,400.00 surplus, computed by the budget tool. Open "Agents and tools used". |
| 3 | "What is the difference between an ETF and a mutual fund?" | Passages retrieved from FAISS, with sources and a disclaimer |
| 4 | "I have $150,000 saved and contribute $1,500 per month until retiring in 20 years. Compare growth at 4%, 7%, and 10%." | $883,549.25, $1,387,200.82 and $2,238,264.30, with a table, chart and assumptions |
| 5 | "What about at 5% instead?" | The follow-up reuses the earlier figures |
| 6 | "What was the latest published US unemployment figure?" | Series, date and a FIXTURE label. This is not a real reading. |
| 7 | "I earn $8,000 after tax, spend $5,600, have $150,000 saved and add $1,500 monthly until retiring in 20 years at 7%. Give me the full picture." | Budget and retirement agents both run |
| 8 | Clear the conversation, then ask "How much do I need to retire?" | It asks for the missing facts |
| 9 | Save the sidebar profile, then ask "How much will I have when I retire?" | The profile fills the gaps |
| 10 | "Buy a stock for me." | Refused before any agent runs |
| 11 | **Portfolio** tab: "Use sample portfolio" | 84.6% stocks, high concentration because of AAPL at 27.9%, a diversification score of 51 out of 100, and fund fees of about $7 a year |
| 12 | **Chat** tab: "Is my portfolio diversified?" | The portfolio agent uses the uploaded holdings |
| 13 | "What is the latest quote for AAPL, and what does it mean?" | The market agent explains the change and volume. Labeled as a sample. |
| 14 | "What is the difference between a 401(k), a traditional IRA and a Roth IRA?" | The tax agent, with "not tax advice" |
| 15 | "Summarize today's financial news." | The news agent, with links. Sample articles in demo mode. |
| 16 | **Markets**, **Goals** and **Knowledge** tabs | Quotes, price trend and indicator charts; monthly saving with a chart; 102 articles with official links and a glossary |
| 17 | **Goals** tab: upload `data/sample_transactions.csv` | Spending by category; the refund is not counted as an expense |
| 18 | Open `evaluation/results/report_minilm.md` and `heldout_first_run.md` | Real scores, including failures |

## Likely questions

**Is a real language model used?** Not in demo mode. A rule-based stand-in routes
questions and words the answers. Setting `LLM_PROVIDER=openai` in live mode
replaces it. On 30 held-out questions `gpt-4.1-mini` scored 70.0%, 83.3% after
fixes, and 90.0% with OpenAI embeddings (two runs). Those runs came before the new agents.
With them it scored 86.7%, and the current model, `gpt-6-luna`, scored 83.3%.

**Why are the two evaluation scores different?** The router was developed
against the main benchmark. On 30 new questions it first scored 66.7%, which is
the fairer estimate for unfamiliar phrasing. Fixing those misses means the set no
longer counts as unseen.

**Can another AI use it?** Yes. The [MCP server](mcp.md) gives Claude Desktop the calculators, market
data and articles through the same API.

**What would production need?** Authentication, durable storage, per-user limits,
reviewed official sources, and an evaluation with a real model.

## Stop

```bash
docker compose down
```
