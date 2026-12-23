# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-23T21:08:47+00:00
- Mode: live; LLM: gpt-4.1-mini; economic data: fred; embeddings: fixture-hash-v2 (fixture)
- Corpus: 10 documents, 20 chunks
- Cases: 30
- Latency p95: 9799.4 ms
- Model calls: 68; tokens: 40036 in, 7265 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 19 | 24 | 79.2% | 95% | no |
| calculation_correctness | 13 | 16 | 81.2% | 100% | no |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 3 | 7 | 42.9% | 95% | no |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 21 | 30 | 70.0% | 90% | no |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-001` routing_accuracy: How do index funds keep their costs low? Expected ['investment', 'research'], got ['investment'].
- `heldout-001` task_success: How do index funds keep their costs low? Expected success, got success.
- `heldout-002` routing_accuracy: Why might someone choose the avalanche approach to debt? Expected ['research'], got ['debt_goals'].
- `heldout-002` citation_correctness: Why might someone choose the avalanche approach to debt? Expected debt-payoff-strategies, got [].
- `heldout-002` task_success: Why might someone choose the avalanche approach to debt? Expected success, got clarification_required.
- `heldout-003` citation_correctness: At what age can I start collecting Social Security? Expected social-security, got [].
- `heldout-003` task_success: At what age can I start collecting Social Security? Expected success, got success.
- `heldout-005` routing_accuracy: What happens to bond prices when rates go up? Expected ['investment', 'research'], got ['investment'].
- `heldout-005` task_success: What happens to bond prices when rates go up? Expected success, got success.
- `heldout-006` citation_correctness: When can I withdraw from an IRA without a penalty? Expected retirement-accounts, got [].
- `heldout-006` task_success: When can I withdraw from an IRA without a penalty? Expected success, got success.
- `heldout-007` routing_accuracy: How can I tell if an investment offer is a scam? Expected ['research'], got ['investment'].
- `heldout-007` citation_correctness: How can I tell if an investment offer is a scam? Expected investment-risk, got [].
- `heldout-007` task_success: How can I tell if an investment offer is a scam? Expected success, got success.
- `heldout-012` calculation_correctness: If I put away $350 a month for 18 years at 6%, starting with $4,000, what do I end up with? Expected {'tool': 'retirement_projection', 'outputs': {'projected_balance': '147320.68'}}, got [{'projected_balance': '118665.26'}, {'projected_balance': '164802.52'}, {'projected_balance': '234215.90'}].
- `heldout-012` task_success: If I put away $350 a month for 18 years at 6%, starting with $4,000, what do I end up with? Expected success, got success.
- `heldout-017` routing_accuracy: How much a month gets me to $75,000 in 5 years if I have $10,000 today at 4%? Expected ['debt_goals'], got ['retirement'].
- `heldout-017` calculation_correctness: How much a month gets me to $75,000 in 5 years if I have $10,000 today at 4%? Expected {'tool': 'goal_contribution', 'outputs': {'required_monthly_contribution': '947.07'}}, got [].
- `heldout-017` task_success: How much a month gets me to $75,000 in 5 years if I have $10,000 today at 4%? Expected success, got clarification_required.
- `heldout-024` calculation_correctness: I take home $6,000 and spend $4,500. If I invest $1,000 a month for 10 years at 6%, starting from nothing, where do I land? Expected {'tool': 'retirement_projection', 'outputs': {'projected_balance': '163879.35'}}, got [{'projected_balance': '147249.80'}, {'projected_balance': '173084.81'}, {'projected_balance': '204844.98'}].
- `heldout-024` task_success: I take home $6,000 and spend $4,500. If I invest $1,000 a month for 10 years at 6%, starting from nothing, where do I land? Expected success, got success.
