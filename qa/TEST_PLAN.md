# Judge test plan

| Phase | Method | Evidence |
|---|---|---|
| Specification | Transcribe organizer contracts and keyword table. Keep ambiguous combinations outside strict oracle sessions. | [Checklist](SPEC_CHECKLIST.md) |
| Baseline | Run the repository tests in-process and over HTTP. Replay official Night 0 from its external JSON with the explicit wave order. Compare every scored field and record the exact explanatory-text comparison. | [Night 0 replies](failures/night0-results.json) |
| Functional | Use small independently calculated cases for all event types, one-night banking state, outcome families, validators and fallback errors. Check subsequent balances and rules, with rule changes in seq order. | `tests/test_functional.py` |
| History | Probe each of the 49 feature keywords and eight built-ins, with explicit keys, inclusion flags, filtered events, windows at −1/0/+1 s around the lower edge, declined history and update-time backfill. Compare every reported fact. | `generators/feature_cases.py`, `oracle/features.py` |
| Delivery | Send actual asynchronous HTTP requests with staggered reverse waves, concurrent identical and conflicting deliveries, interleaved sessions, multiple gaps and deadline probes. No sequential awaiting inside a wave. | `tests/test_concurrency.py` |
| Differential | Render structured rules into English. Generate events and rules with stable seeds, save exact inputs and expected responses, and compare HTTP. Use Hypothesis to sample and shrink short insufficient-funds/available-balance runs. Reduce sequential mismatches by removing nonessential input and recomputing from the oracle. | `tests/test_synthetic.py`, `failures/generated/`, `minimize.py` |
| Stress | Start small and increase accepted history and simultaneous sessions. Use 30 as the judge-like burst width. Separate larger exploratory histories and session populations. Record P50/P95/P99 latency, throughput, response errors/timeouts and server RSS on Linux. | `benchmarks/stress.py`, `benchmarks/results.json` |

## Decision criteria

A status or scored field different from the official artifact or independent oracle fails. Replayed duplicates additionally compare the entire returned body, including the first explanation. Nonempty explanation and basic response shape are checked for synthetic money events. The opt-in fallback test explicitly exercises 422 recovery with invalid wording. In judged valid wording, 422 costs the entire event.

Treat the stated 1.5-second timeout and actual 8-second judge envelope independently. Probe below with a 0.8-second wait and above with a 2.0-second stagger. Allow a localhost window from 1.35 through 1.85 seconds for the configured deadline probe and also test the organizer's 4-second-late delivery pattern. The 2.0-second arrival exercises the timeout contract beyond the judge's documented late-copy schedule.

A failure needs a saved input, expected and actual reply, reproducible command, and relevant source reference. Rule tests use a common decision and reason across simultaneously matching rules. Mixed-action resolution, ignored-field differences in duplicate bodies, cleanup behavior at SESSION_END, and unspecified grader attack branching remain interpretation questions.

The English grammar is open-ended. These cases cover published mechanisms and representative wording, including both outcome positions, combined groups, lists, empty collections and typed literals. Finite samples do not enumerate every grammatical paraphrase. Production tests and their corpus are supplementary evidence and never supply the oracle's expected outputs.
