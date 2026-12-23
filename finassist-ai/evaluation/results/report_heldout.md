# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-23T22:59:23+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: fixture-hash-v2 (fixture)
- Corpus: 10 documents, 21 chunks
- Cases: 30
- Latency p95: 21.8 ms
- Model calls: 74; tokens: 0 in, 0 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 24 | 24 | 100.0% | 95% | yes |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 6 | 7 | 85.7% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 29 | 30 | 96.7% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got [].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
