# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-23T21:13:24+00:00
- Mode: live; LLM: gpt-4.1-mini; economic data: fred; embeddings: fixture-hash-v2 (fixture)
- Corpus: 10 documents, 20 chunks
- Cases: 30
- Latency p95: 8435.4 ms
- Model calls: 70; tokens: 43335 in, 7084 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 21 | 24 | 87.5% | 95% | no |
| calculation_correctness | 15 | 16 | 93.8% | 100% | no |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 5 | 7 | 71.4% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 25 | 30 | 83.3% | 90% | no |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-001` routing_accuracy: How do index funds keep their costs low? Expected ['investment', 'research'], got ['investment'].
- `heldout-001` task_success: How do index funds keep their costs low? Expected success, got success.
- `heldout-005` routing_accuracy: What happens to bond prices when rates go up? Expected ['investment', 'research'], got ['research'].
- `heldout-005` task_success: What happens to bond prices when rates go up? Expected success, got success.
- `heldout-006` citation_correctness: When can I withdraw from an IRA without a penalty? Expected retirement-accounts, got [].
- `heldout-006` task_success: When can I withdraw from an IRA without a penalty? Expected success, got success.
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got [].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
- `heldout-018` routing_accuracy: My goal is $9,000 for a new roof in 18 months. What should I set aside? Expected ['debt_goals'], got [].
- `heldout-018` calculation_correctness: My goal is $9,000 for a new roof in 18 months. What should I set aside? Expected {'tool': 'goal_contribution', 'outputs': {'required_monthly_contribution': '500.00'}}, got [].
- `heldout-018` task_success: My goal is $9,000 for a new roof in 18 months. What should I set aside? Expected success, got clarification_required.
