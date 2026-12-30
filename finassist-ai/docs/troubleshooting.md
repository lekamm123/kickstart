# Troubleshooting

Start with the status page: http://127.0.0.1:8000/api/v1/health/ready. It shows the mode, each
provider, and the number of indexed chunks, which should be 156 with the default search model.

## Starting the app

| What you see | Why | What to do |
|---|---|---|
| `uv: command not found` | uv is not installed | Follow https://docs.astral.sh/uv/, then open a new terminal |
| `The lockfile needs to be updated` | `pyproject.toml` changed | Run `uv lock`, then `uv sync --all-groups` |
| The first start is slow or stops while downloading | The search model is about 90 MB | Check the connection and start again. To avoid the download, set `EMBEDDING_PROVIDER=fixture`, which only matches words. |
| `address already in use` on port 8000 or 8501 | Another copy is running, perhaps in Docker | `docker compose down`, or start on another port with `--port` |
| `demo mode requires LLM_PROVIDER=fixture` | `.env` mixes demo and live settings | Use `APP_MODE=live` with `openai`, or `demo` with `fixture` |
| `live mode with LLM_PROVIDER=openai requires OPENAI_API_KEY` | The key is empty | Add the key to `.env`, or go back to demo mode |
| The page shows `API error` or `connection refused` | The API is not running, or is at another address | Start the API first. The page looks at `API_BASE_URL`, by default `http://127.0.0.1:8000`. |
| A changed `.env` has no effect | Settings are read once, at the start | Restart the API. With Docker, run `docker compose up -d --wait` again. |

## Docker

| What you see | Why | What to do |
|---|---|---|
| `cannot connect to the Docker daemon` | Docker Desktop is not running | Start it and wait until it is ready |
| The containers run in live mode when you wanted a demo | Compose reads `.env` | `docker compose --env-file .env.example up --build -d --wait` |
| Old behavior after a code change | The image was not rebuilt | Add `--build` |
| A container is `unhealthy` | It may have run out of memory; the API can use up to 2 GB | `docker compose logs api`, and give Docker more memory |

## Answers

| What you see | Why | What to do |
|---|---|---|
| The app asks for more information | A calculation needs a figure you did not give | Add it to the question, or save a profile in the sidebar |
| "Part of your question may be unanswered" | No specialist covered that topic. A turn has at most four. | Ask about that topic on its own |
| "this response was withheld" | The answer did not pass the compliance check | Reword the question |
| A question was refused | It looked like a request to trade, to pick a stock or to ignore the rules | Ask how something works instead |
| `partial` status | One specialist failed; the others are shown | Read the warnings under the answer |
| Yearly returns look wrong | In the API, rates are decimals | Send `"0.07"` for 7% |
| Wrong specialist in demo mode | Demo mode routes by fixed rules, not a language model | Use plainer wording, such as "quote for AAPL" |

## Prices, news and economic figures

| What you see | Why | What to do |
|---|---|---|
| SAMPLE or FIXTURE labels | Demo mode, or a live service failed | In demo mode this is normal. In live mode, the warning gives the reason. |
| `the free limit of 25 Alpha Vantage requests a day is used` | Each quote, each price trend and each holding given in shares uses one | Try again the next day, or give holdings a `value` column |
| "An earlier one is shown" | A newer figure was not available | Nothing. The date beside it is correct. |
| A live portfolio takes several seconds | The free plan allows one request a second | Wait. Answers are kept for 30 minutes. |
| `FRED rejected the request (HTTP 400)` | The key is missing or wrong | Check `FRED_API_KEY`, without spaces or quotes |
| Fees or the score say "Unknown" | A symbol is not in the app's list of about 30 | Expected. The app leaves out what it does not know. |

Failed connections and server errors are retried with growing waits, so a short outage may only
look like a slow answer. Refused requests are not retried, because that would use up the limit.

## OpenAI

| What you see | Why | What to do |
|---|---|---|
| `The language model is unavailable right now` (503) | A wrong key, no credit, an unknown model, or an outage | Look for `llm_error` in the API log. Check the key, the billing page and `OPENAI_MODEL`. |
| It stops working from 14 January 2027 | OpenAI shuts down `gpt-4.1-mini` on that date | Set `OPENAI_MODEL=gpt-6-luna` and `OPENAI_REASONING_EFFORT=low` in `.env`, then restart the API |

## Claude Desktop (MCP)

| What you see | Why | What to do |
|---|---|---|
| FinAssist is not in the list of connectors | The configuration was not read | Check the JSON for a missing comma, use full paths, then quit Claude Desktop completely and start it |
| `The FinAssist API did not answer` | The API is not running | Start it, then ask again. Claude Desktop need not restart. |
| `spawn uv ENOENT` | Claude Desktop cannot find uv | Use the full path. Find it with `where uv` on Windows or `which uv` elsewhere. |

## Tests

| What you see | Why | What to do |
|---|---|---|
| Live tests are skipped | They only run when asked for, and need keys | `uv run pytest tests/live -m live -rs`. The OpenAI test costs money. |
| `ruff format --check` fails | A file is not formatted | `uv run ruff format .` |

If none of this helps, run `uv run python scripts/smoke_test.py` against the running app. It names
the first step that fails.
