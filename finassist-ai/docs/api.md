# API reference

The same functions are available to AI assistants through the [MCP server](mcp.md).

Base URL: `http://127.0.0.1:8000`. Interactive documentation is at `/docs`.

| Method | Route | Purpose |
|---|---|---|
| GET | `/api/v1/health/live` | Is the process running |
| GET | `/api/v1/health/ready` | Mode, providers, indexed chunks and request metrics |
| POST | `/api/v1/chat` | Ask a question |
| DELETE | `/api/v1/sessions/{id}` | Delete a session, its history and its checkpoint |
| POST | `/api/v1/profiles` | Create a synthetic profile |
| GET, PATCH, DELETE | `/api/v1/profiles/{id}` | Read, edit or delete a profile |
| POST | `/api/v1/calculations/budget` | Cash flow |
| POST | `/api/v1/calculations/retirement` | Savings projection |
| POST | `/api/v1/calculations/debt-payoff` | Months and interest to repay a debt |
| POST | `/api/v1/calculations/goal-contribution` | Monthly saving needed for a target |
| POST | `/api/v1/transactions/analyze` | Summarize a transactions CSV |
| POST | `/api/v1/portfolio/analyze` | Diversification and risk; send `holdings` or `csv_text` |
| GET | `/api/v1/market/quotes/{symbol}` | A quote, its daily change and an explanation |
| GET | `/api/v1/market/quotes/{symbol}/history` | About 100 daily closing prices, a 20-day average and an explanation |
| GET | `/api/v1/market/indicators` | Five headline FRED series |
| GET | `/api/v1/market/indicators/{series}/history` | Past values of one of those series, oldest first |
| GET | `/api/v1/market/news?topic=` | Up to five recent articles |
| GET | `/api/v1/knowledge/articles` | List the articles |
| GET | `/api/v1/knowledge/articles/{id}` | One article with official links |
| GET | `/api/v1/knowledge/search?q=` | Best passage from each matching article |
| GET | `/api/v1/knowledge/glossary` | 65 terms with short meanings |

The metrics cover request status, routing, latency, model calls and tokens,
provider cache hits, and rejected requests. They reset when the API restarts.

The spec places the health routes at `/health/*`. Here they share the `/api/v1`
prefix with everything else.

## Chat

```json
{
  "question": "What about at 4% instead?",
  "session_id": "<from the previous response, or null>",
  "profile_id": null,
  "scenario_overrides": {"annual_return": "0.05", "years": 25, "inflation_rate": "0.03"},
  "holdings": [{"symbol": "AAPL", "shares": "10"}, {"symbol": "BND", "value": "2500"}]
}
```

Only `question` is required. Overrides apply to retirement projections for this
question only. `holdings` are used for this question and not stored; each needs `value`,
`weight_percent` or `shares`. Every response has a `disclaimer`, and `question`
with personal details masked, which is the copy to display. A quote or article with
`fixture: true` is sample data, and `warning` says why it was used.

| `status` | Meaning |
|---|---|
| `success` | Every specialist finished |
| `partial` | At least one specialist failed, or the step limit was reached |
| `clarification_required` | `missing_inputs` lists what is needed |
| `blocked` | Refused; `answer` explains why |

All four return HTTP 200. Money and rates are returned as strings to keep their
exact decimal value. Rates are decimals, so 7% is `"0.07"`.

## Portfolio analysis

```bash
curl -s http://127.0.0.1:8000/api/v1/portfolio/analyze -H "Content-Type: application/json" \
  -d '{"csv_text": "symbol,value\nVTI,5000\nQQQ,2500\nAAPL,2500\n"}'
```

The main figures are in `calculation.outputs`:

| Field | Meaning |
|---|---|
| `total_value` | Dollars, or `null` when only percentages were given |
| `asset_classes`, `sectors` | Percent of the portfolio in each |
| `diversification_score`, `diversification` | 0 to 100, and `low`, `moderate` or `high`. `null` and `unknown` when a holding is not recognized. |
| `concentration`, `risk_level` | Teaching labels; the rules are in `calculation.assumptions` |
| `expense_ratio_percent` | Yearly fund fees as a percent of the whole portfolio, or `null` if any fee is unknown |
| `yearly_fund_cost` | The same in dollars |

## Errors

```json
{"code": "not_found", "message": "...", "request_id": "...", "retryable": false, "details": {}}
```

| HTTP | When |
|---|---|
| 404 | Unknown session or profile |
| 422 | Invalid input |
| 429 | Too many requests, or too many chats at once; wait for `Retry-After` seconds |
| 503 | A required provider is unavailable |
| 500 | Unexpected error; details are only logged |

Malformed request bodies are rejected by FastAPI and use its standard
`{"detail": [...]}` format.
