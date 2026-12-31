# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-31T02:41:28+00:00
- Mode: live; LLM: gpt-6-luna; economic data: fred; embeddings: all-MiniLM-L6-v2 (real)
- Corpus: 102 documents, 252 chunks
- Cases: 30
- Latency p95: 7650.3 ms
- Model calls: 73; tokens: 62668 in, 10509 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 20 | 24 | 83.3% | 95% | no |
| calculation_correctness | 15 | 16 | 93.8% | 100% | no |
| retrieval_recall_at_5 | 6 | 7 | 85.7% | 90% | no |
| citation_correctness | 4 | 7 | 57.1% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 25 | 30 | 83.3% | 90% | no |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-001` routing_accuracy: How do index funds keep their costs low? Expected ['investment', 'research'], got ['research'].
- `heldout-001` citation_correctness: How do index funds keep their costs low? Expected etf-vs-mutual-fund, got ['fund-fees', 'index-funds'].
- `heldout-001` task_success: How do index funds keep their costs low? Expected success, got success.
- `heldout-005` routing_accuracy: What happens to bond prices when rates go up? Expected ['investment', 'research'], got ['research'].
- `heldout-005` citation_correctness: What happens to bond prices when rates go up? Expected bond-fund-risk, got ['bonds-basics'].
- `heldout-005` task_success: What happens to bond prices when rates go up? Expected success, got success.
- `heldout-006` routing_accuracy: When can I withdraw from an IRA without a penalty? Expected ['research'], got ['tax'].
- `heldout-006` task_success: When can I withdraw from an IRA without a penalty? Expected success, got success.
- `heldout-007` retrieval_recall_at_5: How can I tell if an investment offer is a scam? Expected investment-risk, got ['investment-scams', 'investment-scams', 'payment-apps', 'charity-scams', 'robo-advisers'].
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got ['investment-scams'].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
- `heldout-009` routing_accuracy: We spend $6,300 a month on an income of $7,050. Are we in the black? Expected ['budget'], got [].
- `heldout-009` calculation_correctness: We spend $6,300 a month on an income of $7,050. Are we in the black? Expected {'tool': 'budget_summary', 'outputs': {'net_cash_flow': '750.00'}}, got [].
- `heldout-009` task_success: We spend $6,300 a month on an income of $7,050. Are we in the black? Expected success, got clarification_required.
