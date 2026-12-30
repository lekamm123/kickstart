# MCP server

The [Model Context Protocol](https://modelcontextprotocol.io/) (MCP) lets an AI assistant use
outside tools. `app/mcp_server.py` offers FinAssist's calculators, market data and articles to
Claude Desktop, or to any other MCP client.

```mermaid
flowchart LR
    C[Claude Desktop] <-->|MCP over standard input and output| M[app.mcp_server]
    M -->|REST| A[FinAssist API]
    A --> X[Calculators, agents, articles, market data]
```

The server only forwards requests to the running API. So the same validation, masking and request
limits apply as on the web page, the Alpha Vantage count stays correct, and no key is needed in
the Claude Desktop configuration.

## Set up Claude Desktop

1. Start the API: `docker compose --env-file .env.example up --build -d --wait` for demo mode, or
   `uv run uvicorn app.main:get_app --factory --port 8000`.
2. In Claude Desktop, open **Settings > Developer > Edit Config**. It opens
   `claude_desktop_config.json`. On Windows the folder depends on the
   version: look in `%LOCALAPPDATA%\Claude-Data\claude_...`, or `%APPDATA%\Claude` in older ones. If
   there is no Developer page, edit that file directly while Claude Desktop is closed.
3. Add FinAssist, with the full path to **your** copy of the `finassist-ai` folder:

   ```json
   {
     "mcpServers": {
       "finassist": {
         "command": "uv",
         "args": [
           "--directory", "C:\\path\\to\\kickstart\\finassist-ai",
           "run", "--no-sync", "python", "-m", "app.mcp_server"
         ],
         "env": {"API_BASE_URL": "http://127.0.0.1:8000"}
       }
     }
   }
   ```

   On macOS or Linux, write the path as `/path/to/kickstart/finassist-ai`. If Claude Desktop cannot
   find `uv`, use its full path. If the file already lists other servers, add `finassist` beside them.
4. Quit Claude Desktop completely and start it again.

Then try: "Use FinAssist to work out how much I must save each month to have $20,000 in three
years at 4%, starting with $2,000." The tool returns $464.77.

## Tools

| Tool | What it returns | Outside services in live mode |
|---|---|---|
| `ask_finassist` | An answer from the agents, with sources. Give back `session_id` to follow up. | Language model, others as needed |
| `summarize_budget` | Money left each month | None |
| `project_savings` | A balance after regular saving | None |
| `plan_debt_payoff` | Months and interest to clear a debt | None |
| `plan_savings_goal` | Monthly saving for a target | None |
| `analyze_portfolio` | Mix, diversification score, risk label and fund fees | Alpha Vantage, for holdings given in shares |
| `get_stock_quote` | Latest price | Alpha Vantage |
| `get_price_trend` | Move, high and low over about 100 trading days | Alpha Vantage |
| `get_economic_indicators` | Five US figures | FRED |
| `find_financial_news` | Up to five articles | SerpApi or Tavily |
| `search_finance_articles` | Best passages from the 102 articles | None |
| `explain_term` | Glossary meanings | None |

Two resources can be attached to a chat: `finassist://glossary` and
`finassist://articles/{document_id}`.

## How the protocol is used

- **Transport.** Claude Desktop starts the program and exchanges JSON-RPC messages with it over
  standard input and output. No port is opened.
- **Discovery.** The client asks for the list of tools. Each has a description, a schema for its
  arguments and a note that it only reads. The Python SDK builds the schemas from type hints.
- **Calls.** Arguments are checked against the schema, then sent to the API. Decimals travel as
  text, so amounts stay exact.
- **Errors.** Problems come back as tool errors in plain words, such as "No quote for ZZZZ", so the
  assistant can explain them.
- **Instructions.** The server tells the client to use the calculators for figures, to name sample
  data as invented, and not to turn results into advice.

## Know before you use it

- What you type to Claude Desktop goes to Anthropic first. Use invented figures only.
- With OpenAI switched on in the API, each `ask_finassist` call costs a little. The other tools
  do not use a language model.
- Claude writes the final wording. FinAssist checks its own answers, not what Claude adds.
- Claude Desktop runs on your computer, so the server is meant for local use. It has no login.

## Tests

`tests/e2e/test_mcp.py` connects a real MCP client to the server, calls every tool, and starts the
program the way Claude Desktop does. On 2026-12-28 the server was also
connected to Claude Desktop on Windows, where the savings example above returned $464.77. The other
tools were listed there but not called.
