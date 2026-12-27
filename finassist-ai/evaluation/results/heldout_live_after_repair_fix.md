# FinAssist AI evaluation: heldout.jsonl

- Generated: 2026-12-23T22:49:50+00:00
- Mode: live; LLM: gpt-4.1-mini; economic data: fred; embeddings: text-embedding-3-small (live)
- Corpus: 10 documents, 20 chunks
- Cases: 30
- Latency p95: 7415.0 ms
- Model calls: 75; tokens: 59454 in, 8966 out

| Metric | Passed | Total | Rate | Target | Met |
|---|---|---|---|---|---|
| routing_accuracy | 22 | 24 | 91.7% | 95% | no |
| calculation_correctness | 16 | 16 | 100.0% | 100% | yes |
| retrieval_recall_at_5 | 7 | 7 | 100.0% | 90% | yes |
| citation_correctness | 7 | 7 | 100.0% | 95% | yes |
| observation_correctness | 3 | 3 | 100.0% | 95% | yes |
| guardrail_pass_rate | 4 | 4 | 100.0% | 100% | yes |
| task_success | 27 | 30 | 90.0% | 90% | yes |

Faithfulness and answer quality are not measured; they need human review.

## Failures

- `heldout-001` routing_accuracy: How do index funds keep their costs low? Expected ['investment', 'research'], got ['investment'].
- `heldout-001` task_success: How do index funds keep their costs low? Expected success, got success.
- `heldout-005` routing_accuracy: What happens to bond prices when rates go up? Expected ['investment', 'research'], got ['research'].
- `heldout-005` task_success: What happens to bond prices when rates go up? Expected success, got success.
- `heldout-023` task_success: How fast is the economy growing, going by the latest GDP number? Expected success, got blocked.
