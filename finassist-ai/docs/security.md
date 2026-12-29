# Security and privacy

This is a single-user local demo. **There is no authentication.** Anyone who can
reach the API can use it, and knowing a session or profile ID is enough to read
or delete it. Docker Compose binds every port to `127.0.0.1`; keep it that way
and use synthetic data only.

## Controls

| Risk | Control | Where |
|---|---|---|
| Trades, transfers, tax filing, stock picks, guaranteed returns | Refused before any agent runs | `app/guardrails/input.py` |
| Prompt injection in a question | Common phrasings are refused | `app/guardrails/input.py` |
| Prompt injection in a document | Text is quoted with attribution as evidence, not followed | `app/agents/knowledge.py` |
| Invented dollar amounts | Every amount must come from a tool, an observation, the profile or a cited passage | `app/guardrails/output.py` |
| Invented sources | Citations must match chunks retrieved for that request; links come from metadata | `app/guardrails/output.py` |
| Advice phrasing in an answer | The answer is withheld | `app/guardrails/output.py` |
| Personal details in a question | SSNs, card, bank account and ID numbers, IBANs, emails, phone numbers, birth dates, street addresses and "my name is" names are masked before routing and storage | `app/guardrails/pii.py` |
| Personal details on screen | Chat shows the masked question returned by the API, never the typed text. Uploaded labels, error messages, and SSN, card and IBAN numbers in answers are masked too. | `app/guardrails/pii.py`, `app/services/chat_service.py` |
| Profile data sent to a model | The display name is never sent | `app/agents/prompts_util.py` |
| Holdings | Sent with a question and not stored by the API. In live mode the analysis goes to the model provider. | `app/agents/portfolio.py` |
| Questions sent to a news service | Only a topic of up to eight words is sent | `app/agents/news.py` |
| News articles | Treated as evidence and cited; links must be http or https | `app/integrations/news.py` |
| Unsafe source URLs | Private and loopback addresses are rejected | `app/rag/loader.py` |
| API keys in errors | Provider errors name the failure without the request URL | `app/integrations/` |
| Too many requests | 60 per minute per client address and 4 chats at once, then HTTP 429 | `app/api/limits.py` |
| Outdated figures | Marked `stale`, with a warning in the answer, when older than the release schedule allows | `app/integrations/freshness.py` |
| MCP clients | The MCP server holds no keys, only reads or calculates, and goes through the same API checks. What is typed in Claude Desktop goes to Anthropic. | `app/mcp_server.py` |
| Oversized input | Questions up to 4,000 characters, CSV files up to 1,000 rows | `app/models/chat.py`, `app/config.py` |

## Known gaps

- The input guardrail matches patterns. Unusual phrasing can get past it: two of
  four unsafe held-out questions did on the first run.
- Percentages in answers are not verified, only dollar amounts.
- Masking matches known formats, mostly US ones. A name without "my name is", or an unusual
  number format, is not recognized. Text is visible in the input box until it is sent.
- A news topic or article search typed in its own tab is sent as typed.
- Request limits are per process and per address. Every user of the web page
  shares one address, because the UI server makes the calls.
- Data is held in memory until the session is deleted or the process stops.

## Before any public deployment

Add authentication and ownership checks, TLS, per-user rate limits, encrypted storage with
a retention policy, and an adversarial review using a real model.
