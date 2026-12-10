# Night Watch QA report

**Verdict: the implementation is not ready for correctness-sensitive judging.** The organizer's practice night passed every scored comparison. Independent HTTP tests found four incorrect rule decisions and one sequence-gap contract failure. Production code was unchanged. [Reproductions, expected and actual replies, and source traces](BUG_REPORT.md)

## Baseline

- Commit `2f96d2dd5fd4fce61a28e192d1b29484f0cf2a51`, initially clean. The deliverables add files under `qa/`.
- Linux 7.0.0-44-generic x86_64, Intel Core i5-14500HX, 20 logical CPUs, 14 GiB reported RAM. CPython 3.14.4. Local Uvicorn 0.56.0 with one worker and Starlette 1.10.0. Test dependencies were HTTPX 0.29.0, pytest 9.2.0 and Hypothesis 6.170.40. Repository configuration uses a single worker and one Railway replica, consistent with process-local state. [Resolved packages](failures/dependencies.txt)
- Existing tests with Night 0 enabled passed **86/86 in-process** (3.50 s) and **86/86 over HTTP** (3.67 s). The existing compiler diagnostic reported 1,277/1,281 structurally correct translations, with four mismatches. That corpus sometimes grades structural equivalence differently from observable API behavior. [In-process result](failures/baseline-in-process.txt) · [HTTP result](failures/baseline-http.txt)
- Official Night 0 returned 7/7 correct HTTP statuses and graded bodies, with wave delivery order 1, 2, 4, 3, 5, 6, 7. Its only textual difference was the unscored explanation at seq 6. The service gave HOLD, ACCOUNT_TAKEOVER, R-ATO-03, balance 65000, and all four exact facts. Both explanations cited the same matched rule and facts. [Official versus actual replies](failures/night0-results.json)

### Organizer artifact fingerprints

| File | SHA-256 |
|---|---|
| Night_Watch_Problem_Statement.pdf | `dddc3c9672f06600780e4ff187b039eff09a96a75a37ea939e4e5e8e5f27ff93` |
| Night_Watch_Rule_Language.pdf | `430bd5bc66e59d053ec5e6196f2e5f7f85a370b799272c07552ea72515dc6404` |
| Night_Watch_Night_0.json | `d6519716a420d0297d322d9793291680e7938687232bc98f3be4b12d6786ed2b` |

## Independent test results

| Suite | Passed | Failed | Coverage |
|---|---:|---:|---|
| Functional and Night 0 | 131 | 4 | All event types, all comparison operators and all 49 history feature keywords. Also ledger, verdicts, freeze, default/stop/priority, typed rules and compilation recovery. |
| Ordering, replay and concurrency | 4 | 1 | Reverse wave of 29 including a duplicate and conflict, interleaved isolation, below/above threshold, multiple gaps and judge-late arrivals. |
| Synthetic, property-based and long history | 22 | 0 | 20 seeded 60-event nights with generated rules and updates, 20 Hypothesis examples inside one test, one deterministic 1,000-event history with a rule update. |
| **Total** | **157** | **5** | **162 collected, 17.83 seconds** |

The rule parser regressions were reduced to three deliveries each. The gap failure has a four-delivery reproduction with the arrival schedule and a replay of both changed responses. Seeds and expected outputs are retained in `failures/generated/`. The reference model uses the organizer's semantics and scans the accepted prefix. The HTTP harness uses independent concurrent requests per wave and compares full duplicate responses. [Pytest output](failures/pytest-summary.txt) · [Scope and timing tolerances](TEST_PLAN.md)

## Local stress results

Bursts were capped at 30, matching the organizer's stated load guidance. Session counts up to 150 and histories up to 15,000 are exploratory because the documents give no numeric limits for either. Each latency includes real loopback HTTP. Throughput is measured for the sampled batches, excluding history prefill and session setup. P95/P99 use nearest rank and the single-session phase has six requests. RSS is the local server process's Linux resident set size. The server had already processed functional tests.

| Phase | Samples | Req/s | P50 ms | P95 ms | P99 ms | Max ms | End RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| ~100 events | 90 | 548.8 | 44.0 | 46.9 | 47.2 | 47.2 | 45.3 |
| ~1,000 events | 90 | 513.5 | 46.4 | 49.5 | 49.8 | 49.8 | 48.0 |
| ~5,000 events | 90 | 548.1 | 41.6 | 45.5 | 46.3 | 46.3 | 60.4 |
| ~15,000 events | 90 | 538.6 | 42.0 | 46.8 | 46.9 | 46.9 | 91.5 |
| 1 open session | 6 | 753.2 | 1.28 | 1.42 | 1.42 | 1.42 | 91.5 |
| 30 open sessions | 180 | 643.1 | 27.4 | 40.7 | 42.8 | 43.0 | 92.0 |
| 150 open sessions | 900 | 641.1 | 27.7 | 41.0 | 42.7 | 43.2 | 95.1 |

All 1,446 sampled requests returned HTTP 200 with correct checked money and feature fields. No observed timeouts or network errors. P99 stayed under 50 ms in this workload. Increasing history from 100 to 15,000 roughly doubled process RSS. Ended nights remain in the process's session mapping, so these measurements are not a memory bound for a 48-hour run. [Raw measurements](benchmarks/results.json)

## Verification scope

The tests ran on localhost HTTP. Deployed HTTPS, cold start under the 90-second limit, and 48-hour uptime were outside the measured run. The configurable HTTPS client can use any authorized target. Hidden fraud branches and mixed-outcome precedence cannot be reconstructed from the published inputs. Natural-language variants and invalid request schemas were sampled, and benchmark results describe the tested feature mix and host. No estimated judge score is assigned. [Commands](README.md)
