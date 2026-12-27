# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-27T02:14:27+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: all-MiniLM-L6-v2 (real)
- Corpus: 57 documents, 156 chunks
- Cases: 30
- Latency p95: 58.0 ms
- Model calls: 77; tokens: 0 in, 0 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 24 | 24 | 100.0% | 95% | yes |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 7 | 7 | 100.0% | 95% | yes |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 30 | 30 | 100.0% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

None.
