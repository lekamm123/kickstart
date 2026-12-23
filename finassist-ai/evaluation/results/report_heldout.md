# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-23T20:13:20+00:00
- Mode: demo; LLM: fixture; embeddings: fixture-hash-v2 (fixture)
- Corpus: 10 documents, 20 chunks
- Cases: 30
- Latency p95: 160.2 ms

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 24 | 24 | 100.0% | 95% | yes |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 5 | 7 | 71.4% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 28 | 30 | 93.3% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-006` citation_correctness: When can I withdraw from an IRA without a penalty? Expected retirement-accounts, got ['social-security'].
- `heldout-006` task_success: When can I withdraw from an IRA without a penalty? Expected success, got success.
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got [].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
