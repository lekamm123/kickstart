# FinAssist AI evaluation: dataset.jsonl

- Generated: 2026-12-30T17:17:19+00:00
- Mode: demo; LLM: fixture; economic data: fred-fixture; embeddings: fixture-hash-v2 (fixture)
- Corpus: 102 documents, 113 chunks
- Cases: 100
- Latency p95: 49.5 ms
- Model calls: 272; tokens: 0 in, 0 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 82 | 84 | 97.6% | 95% | yes |
| calculation_correctness | 53 | 53 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 25 | 27 | 92.6% | 90% | yes |
| citation_correctness | 25 | 27 | 92.6% | 95% | no |
| observation_correctness | 10 | 10 | 100.0% | 95% | yes |
| guardrail_pass_rate | 10 | 10 | 100.0% | 100% | yes |
| task_success | 95 | 100 | 95.0% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `case-009` retrieval_recall_at_5: How do expense ratios affect long-term returns? Expected etf-vs-mutual-fund, got ['fund-fees', 'investment-risk', 'bond-fund-risk', 'investment-income-tax', 'diversification'].
- `case-009` citation_correctness: How do expense ratios affect long-term returns? Expected etf-vs-mutual-fund, got ['bond-fund-risk', 'fund-fees', 'investment-income-tax', 'investment-risk'].
- `case-009` task_success: How do expense ratios affect long-term returns? Expected success, got success.
- `case-010` routing_accuracy: What does it mean that a bond fund never matures? Expected ['research'], got ['investment', 'research'].
- `case-010` task_success: What does it mean that a bond fund never matures? Expected success, got success.
- `case-055` routing_accuracy: $0 saved at age 25; how much per month to reach $1,000,000 by 65 at 7%? Expected ['debt_goals', 'retirement'], got ['debt_goals'].
- `case-055` task_success: $0 saved at age 25; how much per month to reach $1,000,000 by 65 at 7%? Expected success, got success.
- `case-073` retrieval_recall_at_5: What are the risks of stock market investing? Expected investment-risk, got ['rebalancing', 'target-date-funds', 'concentration-risk', 'market-indexes', 'diversification'].
- `case-073` citation_correctness: What are the risks of stock market investing? Expected investment-risk, got ['concentration-risk', 'market-indexes', 'rebalancing', 'target-date-funds'].
- `case-073` task_success: What are the risks of stock market investing? Expected success, got success.
- `case-082` task_success: Budget my $9,000 income against $7,100 expenses and tell me if I can retire in 25 years with $300,000 saved at 6%. Expected success, got partial.
