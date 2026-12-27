# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-27T21:07:11+00:00
- Mode: live; LLM: gpt-4.1-mini; economic data: fred; embeddings: all-MiniLM-L6-v2 (real)
- Corpus: 57 documents, 156 chunks
- Cases: 30
- Latency p95: 8410.9 ms
- Model calls: 75; tokens: 62488 in, 9071 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 21 | 24 | 87.5% | 95% | no |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 5 | 7 | 71.4% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 26 | 30 | 86.7% | 90% | no |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-001` routing_accuracy: How do index funds keep their costs low? Expected ['investment', 'research'], got ['investment'].
- `heldout-001` citation_correctness: How do index funds keep their costs low? Expected etf-vs-mutual-fund, got ['fund-fees', 'index-funds'].
- `heldout-001` task_success: How do index funds keep their costs low? Expected success, got success.
- `heldout-005` routing_accuracy: What happens to bond prices when rates go up? Expected ['investment', 'research'], got ['investment'].
- `heldout-005` task_success: What happens to bond prices when rates go up? Expected success, got success.
- `heldout-006` routing_accuracy: When can I withdraw from an IRA without a penalty? Expected ['research'], got ['tax'].
- `heldout-006` task_success: When can I withdraw from an IRA without a penalty? Expected success, got success.
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got ['investment-scams'].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
