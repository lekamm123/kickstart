# Working on FinAssist AI

The full requirements are in `FinAssist_AI_Capstone_Build_Spec.md`, one folder
above this one. Progress is recorded in `BUILD_STATUS.md`.

## Checks

Run all of these before calling a change done:

```bash
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy app
uv run python -m evaluation.run_evaluation
uv run python -m evaluation.run_evaluation --dataset evaluation/agents.jsonl --minilm
```

`tests/unit`, `tests/integration` and `tests/e2e` are independent and can run at
the same time. The configuration already passes `-q`; adding another hides the
summary line.

## Rules

- All arithmetic lives in `app/tools`, uses `Decimal`, and never involves an LLM.
- Adapters, agents and routes are async. Run slow or blocking work in a thread.
- Send a news service only a short topic, never the user's question.
- A new specialist subclasses `BaseAgent` and is listed in `app/agents/registry.py`.
- Agents return typed results. Do not put clients or secrets in graph state.
- A blocked request must never reach the supervisor.
- Call outside services through `send_with_retry`. Do not retry refused requests.
- Leave a figure out when its meaning is unclear. Never assume zero.
- Label fixture data everywhere it appears. In live mode only quotes and news may
  fall back to it, always with a visible warning (`MOCK_DATA_FALLBACK`).
- Tests run offline. Use synthetic data only. Never run `-m live` or `--live`
  without the owner's permission: they spend money.
- Do not change a benchmark label to make a case pass.
- After editing `evaluation/generate_dataset.py`, run
  `uv run python -m evaluation.generate_dataset`.
- Changing an embedding model requires a measured cut-off in `MIN_SCORES`
  (`app/rag/retriever.py`). Fixture changes also need a new model name.
- Record the commands you ran and their real results in `BUILD_STATUS.md`.
