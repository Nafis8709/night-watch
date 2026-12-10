# Adversarial judge simulation

Target `bc14ee6` on localhost. Seed `20261210`. Expected replies came from the independent QA oracle or the organizer's Night 0 file. The runner held the overlapping request-wave budget at 30, including while later sequence numbers were waiting. It retained every delivery and expected reply in the compressed corpus and saved reviewable failures as standalone replay JSON.

| Profile | Nights | HTTP deliveries | Deliveries with differences |
|---|---:|---:|---:|
| Mixed judge | 1,142 | 25,630 | 0 |
| Targeted rule edges | 120 | 768 | 72 |
| Total | 1,262 | 26,398 | 72 |

The mixed run included 1,000 generated nights, 142 fixed cases, and 112 combined pressure nights. Each pressure night drains and restores funds across two hours with reverse sequence delivery, duplicate and conflicting inputs, a queued rule update, held INTERNAL transfers, incoming credit, a frozen account, verdicts, and history-dependent decisions. The remaining generated families exercise grouped conditions, card history at a one-second boundary, held INTERNAL credits, and randomized traffic. That profile runs the judge's documented late-copy schedule. The separate stricter deadline probe for NW-001 remains in the QA suite.

## Reproduced findings

RL §§1.4 and 1.6 specify that an undefined feature is missing. RL §2 defines these card features by card ID and defines the 20-minute bill count with the current event excluded. Each failing rule applies DECLINE when its described value is missing. The service compiled a different, defined feature and applied the default APPROVE instead.

| Requested history feature | Fact reported by the service | Minimal observed balance after payment | Reproduction |
|---|---|---|---|
| Count card payments at the same merchant over 10 minutes | `f.card_count_10m: 0` | Expected 1000, got 990 | [Four deliveries](cases/adversarial/merchant-card-count.json) |
| Find the largest previous card payment at the same merchant over 30 minutes | `f.card_max_30m: 71` | Expected 929, got 919 | [Five deliveries](cases/adversarial/merchant-card-max.json) |
| Count bill payments from the same account over 20 minutes including this event | `f.bills_20m: 0` | Expected 1000, got 990 | [Four deliveries](cases/adversarial/inclusive-bill-count.json) |

Each pattern reproduced in 24 generated nights. The controls for an unlisted 11-minute card window and nested mixed-type membership passed in 24 nights each. The three failures point to two related compiler behaviors. The parser does not recognize merchant scope as a history key. Feature selection only uses current-event inclusion to distinguish multiple candidates and can accept a sole candidate with different inclusion semantics. [History key and feature selection](../app/compiler/phrases.py#L204)

## Reproduce

```bash
export BASE_URL=http://127.0.0.1:8765
.venv/bin/python -m qa.replay qa/cases/adversarial/merchant-card-count.json
.venv/bin/python -m qa.replay qa/cases/adversarial/merchant-card-max.json
.venv/bin/python -m qa.replay qa/cases/adversarial/inclusive-bill-count.json
.venv/bin/python -m pytest -q qa/tests/test_judge_regressions.py
.venv/bin/python -m qa.judge --seed 20261210 --nights 1000 --output /tmp/night-watch-mixed-new
.venv/bin/python -m qa.judge --rule-edges --generated-only --seed 20261210 --nights 120 --output /tmp/night-watch-edges-new
```

The differing profiles compare against the independent expected history. These totals describe the exercised cases rather than an estimated competition score. [Machine-readable results](judge/results.json)
