# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-31T02:33:09+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: all-MiniLM-L6-v2 (real)
- Corpus: 102 documents, 252 chunks
- Cases: 30
- Latency p95: 45.9 ms
- Model calls: 77; tokens: 0 in, 0 out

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

- `heldout-007` retrieval_recall_at_5: How can I tell if an investment offer is a scam? Expected investment-risk, got ['investment-scams', 'investment-scams', 'payment-apps', 'charity-scams', 'robo-advisers'].
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got ['charity-scams', 'investment-scams', 'payment-apps'].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
