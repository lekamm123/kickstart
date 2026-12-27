# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-27T02:13:14+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: fixture-hash-v2 (fixture)
- Corpus: 57 documents, 68 chunks
- Cases: 30
- Latency p95: 25.7 ms
- Model calls: 76; tokens: 0 in, 0 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 24 | 24 | 100.0% | 95% | yes |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 6 | 7 | 85.7% | 90% | no |
| citation_correctness | 6 | 7 | 85.7% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 29 | 30 | 96.7% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-007` retrieval_recall_at_5: How can I tell if an investment offer is a scam? Expected investment-risk, got ['investment-scams', 'comparing-retirement-accounts', 'financial-advisers', 'education-savings-529', 'emotions-investing'].
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got ['comparing-retirement-accounts', 'education-savings-529', 'financial-advisers', 'investment-scams'].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
