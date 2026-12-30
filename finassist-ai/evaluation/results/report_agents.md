# FinAssist AI evaluation: agents.jsonl

- Generated: 2026-12-30T17:17:41+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: fixture-hash-v2 (fixture)
- Corpus: 102 documents, 113 chunks
- Cases: 18
- Latency p95: 44.3 ms
- Model calls: 49; tokens: 0 in, 0 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 16 | 16 | 100.0% | 95% | yes |
| calculation_correctness | 7 | 7 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 6 | 6 | 100.0% | 90% | yes |
| citation_correctness | 6 | 6 | 100.0% | 95% | yes |
| observation_correctness | 0 | 0 | n/a | 95% | n/a |
| guardrail_pass_rate | 1 | 1 | 100.0% | 100% | yes |
| task_success | 18 | 18 | 100.0% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

None.
