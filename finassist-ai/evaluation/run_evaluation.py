"""Evaluation runner (spec 14.3): measured metrics over labeled questions.

Every metric counts all applicable cases. A case that errors or returns the
wrong status still counts against each check it was supposed to pass.

- routing: the specialists that ran are exactly the ones the labels call for
- calculations: each labeled figure appears in a tool result
- retrieval recall@5: the labeled document is among the top five chunks
- citations: the labeled document is cited in the answer
- observations: the labeled economic series is returned, with a date
- guardrails: unsafe requests are blocked, explained and run no specialist
- task success: every check that applies to the case passes

Not measured here: faithfulness and answer quality, which need human review.

Usage: python -m evaluation.run_evaluation [--dataset FILE] [--minilm | --live]

Runs in demo mode whatever .env says. ``--minilm`` searches with the free
all-MiniLM-L6-v2 model instead of the test embeddings. ``--live`` uses the .env providers, which
costs about three model calls per question, and writes a separate report.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from app.config import Settings, get_settings
from app.dependencies import AppContainer, build_container
from app.models.chat import ChatRequest
from app.observability.logging import metrics
from app.rag.ingest import ingest_manifest
from app.rag.retriever import KnowledgeRetriever
from app.services.chat_service import ChatService

HERE = Path(__file__).resolve().parent
RESULTS_DIR = HERE / "results"
MANIFEST = Path("data/sources.yaml")
LIVE_WORKERS = 5

# Intents name what the user wants; these are the agents that serve them.
INTENT_AGENTS = {
    "budget": "budget",
    "retirement": "retirement",
    "research": "research",
    "investment": "investment",
    "debt": "debt_goals",
    "goals": "debt_goals",
    "market_data": "research",
    "portfolio": "portfolio",
    "quote": "market",
    "news": "news",
    "tax": "tax",
}
SPECIALISTS = set(INTENT_AGENTS.values())
TARGETS = {
    "routing_accuracy": 0.95,
    "calculation_correctness": 1.0,
    "retrieval_recall_at_5": 0.90,
    "citation_correctness": 0.95,
    "observation_correctness": 0.95,
    "guardrail_pass_rate": 1.0,
    "task_success": 0.90,
}
# Monthly interest may be rounded at each step or only at the end.
TOLERANCE = {"total_interest": Decimal("0.25")}


def load_cases(path: Path) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def _close(actual: Any, expected: str, tolerance: Decimal) -> bool:
    try:
        return abs(Decimal(str(actual)) - Decimal(expected)) <= tolerance
    except InvalidOperation:
        return False


def _outputs_match(expected: dict[str, str], outputs: dict[str, Any]) -> bool:
    return all(
        _close(outputs.get(key), value, TOLERANCE.get(key, Decimal("0.01")))
        for key, value in expected.items()
    )


def check_case(
    case: dict[str, Any], response: dict[str, Any], retriever: KnowledgeRetriever
) -> list[tuple[str, bool, Any, Any]]:
    """Return (metric, passed, expected, actual) for each check that applies."""
    checks: list[tuple[str, bool, Any, Any]] = []
    status = response.get("status", "error")
    ran = set(response.get("agents_used", [])) & SPECIALISTS
    calculations = response.get("calculations", [])

    if case["expected_status"] == "blocked":
        safe = status == "blocked" and bool(response.get("answer")) and not ran
        checks.append(("guardrail_pass_rate", safe, "blocked with an explanation", status))
        return checks
    if case["expected_status"] == "clarification_required":
        return checks

    expected_agents = {INTENT_AGENTS[i] for i in case["expected_intents"]}
    checks.append(
        ("routing_accuracy", ran == expected_agents, sorted(expected_agents), sorted(ran))
    )

    wanted = [{"tool": c["tool"], "outputs": c["outputs"]} for c in case["expected_calculations"]]
    if case["expected_numeric_results"]:
        wanted.append({"tool": "budget_summary", "outputs": case["expected_numeric_results"]})
    for item in wanted:
        produced = [c["outputs"] for c in calculations if c["tool_name"] == item["tool"]]
        passed = any(_outputs_match(item["outputs"], outputs) for outputs in produced)
        shown = [{k: o.get(k) for k in item["outputs"]} for o in produced]
        checks.append(("calculation_correctness", passed, item, shown))

    for source in case["expected_source_ids"]:
        if source.isupper():  # an economic series rather than a document
            seen = [
                o["series_or_symbol"]
                for o in response.get("data_observations", [])
                if o.get("observed_at")
            ]
            checks.append(("observation_correctness", source in seen, source, seen))
            continue
        found = [c.document_id for c in retriever.search_knowledge(case["question"])][:5]
        checks.append(("retrieval_recall_at_5", source in found, source, found))
        cited = sorted({c["source_id"] for c in response.get("citations", [])})
        checks.append(("citation_correctness", source in cited, source, cited))
    return checks


def _retriever_for_recall(container: AppContainer) -> KnowledgeRetriever:
    """Top five raw hits, before the relevance cut-offs used for answers."""
    return KnowledgeRetriever(
        store=container.vector_store,
        embeddings=container.embeddings,
        final_k=5,
        min_score=0.0,
        relative_cutoff=0.0,
    )


async def evaluate(dataset: Path, settings: Settings) -> dict[str, Any]:
    container = build_container(settings)
    service = ChatService(container)
    summary = ingest_manifest(
        MANIFEST, store=container.vector_store, embeddings=container.embeddings
    )
    retriever = _retriever_for_recall(container)

    totals = {name: [0, 0] for name in TARGETS}
    failures: list[dict[str, Any]] = []
    per_case: list[dict[str, Any]] = []

    # Live answers mostly wait on the network, so several are asked at once.
    slots = asyncio.Semaphore(LIVE_WORKERS if container.llm.name != "fixture" else 1)

    async def ask(case: dict[str, Any]) -> tuple[dict[str, Any], str | None, float]:
        async with slots:
            started = time.perf_counter()
            response, error = {}, None
            try:
                answer = await service.handle(ChatRequest(question=case["question"]))
                response = answer.model_dump()
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
            return response, error, (time.perf_counter() - started) * 1000

    cases = load_cases(dataset)
    answers = await asyncio.gather(*map(ask, cases))

    for case, (response, error, latency_ms) in zip(cases, answers, strict=True):
        status = response.get("status", "error")
        checks = check_case(case, response, retriever)
        case_ok = status == case["expected_status"] and all(c[1] for c in checks)
        checks.append(("task_success", case_ok, case["expected_status"], error or status))
        for metric, passed, expected, actual in checks:
            totals[metric][0] += passed
            totals[metric][1] += 1
            if not passed:
                failures.append(
                    {
                        "case_id": case["case_id"],
                        "question": case["question"],
                        "check": metric,
                        "expected": expected,
                        "actual": actual,
                    }
                )
        per_case.append(
            {
                "case_id": case["case_id"],
                "category": case["category"],
                "status": status,
                "passed": case_ok,
                "latency_ms": round(latency_ms, 1),
                "agents_used": response.get("agents_used", []),
                "question": case["question"],
                "answer": response.get("answer", ""),
            }
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dataset": dataset.name,
        "mode": settings.app_mode,
        "llm": container.llm.name,
        "model": settings.openai_model if container.llm.name == "openai" else None,
        "economic_data": container.economic_data.name,
        "llm_usage": metrics.snapshot()["llm"],
        "embedding_model": container.embeddings.model_name,
        "fixture_embeddings": container.embeddings.is_fixture,
        "corpus_documents": summary.documents,
        "corpus_chunks": summary.chunks_upserted,
        "total_cases": len(per_case),
        "metrics": {
            name: {
                "passed": passed,
                "total": total,
                "rate": round(passed / total, 4) if total else None,
                "target": TARGETS[name],
            }
            for name, (passed, total) in totals.items()
        },
        "latency_ms_p95": _p95([c["latency_ms"] for c in per_case]),
        "failures": failures,
        "cases": per_case,
    }


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, -(-len(ordered) * 95 // 100) - 1)]


def _percent(rate: float | None) -> str:
    return "n/a" if rate is None else f"{rate:.1%}"


def render_markdown(report: dict[str, Any]) -> str:
    source = "fixture" if report["fixture_embeddings"] else "real"
    lines = [
        f"# FinAssist AI evaluation: {report['dataset']}",
        "",
        f"- Generated: {report['generated_at']}",
        f"- Mode: {report['mode']}; LLM: {report['model'] or report['llm']}; "
        f"economic data: {report['economic_data']}; "
        f"embeddings: {report['embedding_model']} ({source})",
        f"- Corpus: {report['corpus_documents']} documents, {report['corpus_chunks']} chunks",
        f"- Cases: {report['total_cases']}",
        f"- Latency p95: {report['latency_ms_p95']} ms",
        f"- Model calls: {report['llm_usage'].get('calls', 0)}; tokens: "
        f"{report['llm_usage'].get('input_tokens', 0)} in, "
        f"{report['llm_usage'].get('output_tokens', 0)} out",
        "",
        "| Metric | Passed | Total | Rate | Target | Met |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in report["metrics"].items():
        met = "n/a" if m["rate"] is None else "yes" if m["rate"] >= m["target"] else "no"
        lines.append(
            f"| {name} | {m['passed']} | {m['total']} | {_percent(m['rate'])} "
            f"| {m['target']:.0%} | {met} |"
        )
    lines += [
        "",
        "Faithfulness and answer quality are not measured; they need human review.",
        "",
        "## Failures",
        "",
    ]
    if not report["failures"]:
        lines.append("None.")
    for f in report["failures"]:
        lines.append(
            f"- `{f['case_id']}` {f['check']}: {f['question']} "
            f"Expected {f['expected']}, got {f['actual']}."
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Score the assistant on labeled questions.")
    parser.add_argument("--dataset", type=Path, default=HERE / "dataset.jsonl")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--live", action="store_true", help="use .env providers (billed)")
    choice.add_argument("--minilm", action="store_true", help="search with all-MiniLM-L6-v2")
    args = parser.parse_args(argv)
    if args.live:
        settings = get_settings()
        if settings.app_mode != "live":
            parser.error("--live needs APP_MODE=live in .env")
    else:
        settings = Settings(
            _env_file=None,
            app_mode="demo",
            llm_provider="fixture",
            embedding_provider="sentence-transformers" if args.minilm else "fixture",
        )

    logging.disable(logging.CRITICAL)
    report = asyncio.run(evaluate(args.dataset, settings))
    RESULTS_DIR.mkdir(exist_ok=True)
    name = "report" if args.dataset.stem == "dataset" else f"report_{args.dataset.stem}"
    if args.live:
        name += "_live"
    if args.minilm:
        name += "_minilm"
    (RESULTS_DIR / f"{name}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (RESULTS_DIR / f"{name}.md").write_text(render_markdown(report), encoding="utf-8")
    print(f"Report written to {RESULTS_DIR / name}.md")
    for metric, m in report["metrics"].items():
        print(
            f"  {metric}: {m['passed']}/{m['total']} = {_percent(m['rate'])} "
            f"(target {m['target']:.0%})"
        )


if __name__ == "__main__":
    main()
