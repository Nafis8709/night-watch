# Independent review of Night Watch QA

I reviewed the organizer's Problem Statement (PS), Rule Language (RL), and all seven Night 0 deliveries against the QA suite at `bd70f77`. The archived checksums match the source files used in the initial run. I scoped changes to `qa/`. I used production copies only as HTTP targets for the control and mutation runs. [Original source fingerprints and baseline](TEST_REPORT.md)

## Findings and changes

| Finding | Why it mattered | Revision |
|---|---|---|
| Ignoring stop survived the original focused checks. | The rule after the stop read a fact but could never match the fixture's transfer. Reporting that fact exercised PS §8.2, while the stop itself had no observable effect. | Make the later rule match. Check that the match is absent and its read fact is still present. |
| Several feature tests passed with the feature damaged. | The same event and reception hour, exclusively eligible history rows, transfer-only memo history, and a percentage that evaluates to zero even with rounding hid faults. | Diverge `ts` and `received_at`. Supply known payees and 100/101 taka card payments, add cash-out memo history, and use a nonzero fraction that rounds differently from flooring. |
| Twenty saved general random nights yielded 59 distinct verdict events and zero references to events with a HOLD decision. | Random event types were varied, but random references almost always missed the state needed to exercise capture or release. The original generator also used one external payee and nearly fixed devices and timing relationships. | Add three seeded reservation traces guaranteed to exercise capture, release, duplicate HOLD replay, cross-hour capacity and spendable INTERNAL overflow credits. Add a hand-calculated ledger witness and wrong-customer/wrong-payee beneficiary distractors. |
| The oracle could treat ignored request fields as real fields. | A LOGIN with an extra `amount` entered the money path. Extra `geo` on a CARD_TXN could create a built-in fact. PS §7.2 says to ignore unlisted fields. | Use the documented event type and applicable fields for ledger and feature evaluation. Guard oracle fixture construction against repeated seqs, non-increasing `ts`, and impossible `received_at`. |
| A single transport exception aborted the entire batch. Duplicate body comparison used Python equality. | A timeout could hide completed siblings. Python treated boolean `true` and number `1` as equal in replayed extensions. An empty Night 0 dataset could vacuously pass. | Preserve sibling replies and label transport failures. Enforce an eight-second total decision request deadline. Compare replayed JSON values by type. Validate Night 0 metadata and pin its actual delivery order and the scored HOLD facts. Keep new run artifacts out of the archived evidence by default. |
| One reverse-wave test assumed a 14 ms stagger guaranteed the winner of a same-seq conflict. | The contract guarantees first accepted payload wins. Delivery can race independently of task creation order. | Compare conflicts against a known accepted payload in the reverse wave. Add a simultaneous conflict case that allows either winner but checks the exact replay and next available balance. A mock transport gate independently proves that the batch runner can make progress only with overlapping requests. |
| The suite required 422 for two deliberately malformed spoken strings. | RL §1.8 specifies recovery when compilation fails. The grader's English is guaranteed valid, and 422 is never its expected result. A particular invalid string need not trigger failure across compilers. | Run the malformed-string probes as opt-in recovery tests. Keep all required valid-rule tests strict. |
| The reducer could renumber a gapped fixture and delete a referenced event, silently changing the meaning under investigation. | Finding a mismatch of the same field after changing the expected value or status is weaker evidence. | Require a contiguous source fixture, preserve earlier verdict targets, and keep the target's expected value and compared statuses fixed while reducing. |
| The rule AST inventory was broader than observed composition. | Earlier fixtures covered each operator but provided no five-level witness and no explicit null-literal equality/inequality witness. | Add five levels of nested scopes, null literals, and the published “something other than” wording. Tie the separate phrase inventory to the 49 independently transcribed feature keys. |

## Specification and report cross-check

- **Night 0.** The wave table says 4 before 3. The scored expected body uses HOLD at seq 6, available balance 65,000, and four facts. The replay keeps the organizer's expected status and body.
- **Oracle independence.** Imports in the oracle, fixture generators and QA assertions are from Python, test dependencies, or `qa`. The keyword table has the same public names as production because both implement RL §2. The reference scans accepted events and evaluates authored structured conditions. The production parser provides no expected answer. The separate mutation runner intentionally starts copies of production code.
- **NW-002 through NW-005.** The first-seen comparison is calendar days and the named verdict sequence is absent on a transfer. A rooted-device value and a per-customer card-payment tally are both undefined concepts under the published table, so their missing checks should match. These expectations still hold on review. Unknown keyword names may be omitted or echoed as null.
- **NW-001.** The earlier 2.0-second probe remains a valid test of the configured 1.5-second timeout. PS §6.2 says the grader delivers late copies at least four seconds after the slot is given up. The judge-shaped late-copy case passes, so the shorter probe does not establish a failure on that arrival pattern. The release may still answer too slowly against the configured deadline while staying below the eight-second HTTP budget.

## Mutation evidence

I used one changed site per mutant, temporary application directories and a fresh loopback server for each run. Each before/after pair used the same named pytest profile. Both unmodified controls passed the union of selected profiles. A detection required a new assertion failure. Setup or transport errors alone did not count. These figures describe the selected fault and witness set. [All 23 faults, profiles, and witness IDs](mutations/results.json)

**Focused profiles detected 15 of 23 faults before the review and 23 of 23 after it.** The eight newly detected faults were ignored stop, reception time used for the hour fact, ignored new-payee and small-card filters, missing INTERNAL overflow credit, skipped latest cash-out memo, rounding instead of flooring, and an ignored beneficiary payee key. The original profiles already detected reversed comparisons and priority, lost balance debits, ignored freezes, duplicate reprocessing, ignored conflicts, invalid early gap advancement, an exclusive window boundary and misuse of reception time in history and capacity.

To repeat against the current suite from the repository root:

```bash
.venv/bin/python -m qa.mutations.run --output /tmp/night-watch-mutants
```

For the earlier comparison, extract the prior `qa/` into a separate directory with `git archive bd70f77 qa`, then use `--suite` pointing at that directory and a separate `--output`. The runner always takes the unmodified application from this checkout. The included result file retains assertion witnesses for both revisions.

## Verification

- The revised suite ran on the unchanged service with the pinned Python environment and local HTTP. **173 passed, 5 failed, 2 skipped** in 17.13 seconds. All five failures match NW-001 through NW-005. The 173 passes include Night 0, eight harness checks, and the three seeded reservation traces.
- Both opt-in compilation recovery checks passed separately. The stricter reducer reproduced and reduced the payee-age mismatch from six deliveries to three. The benchmark smoke run checked 144 replies with no HTTP errors, transport timeouts, or wrong checked fields.
- Ruff checks, formatting, and `git diff --check` passed. Application source in the working tree matched the starting revision.

## Remaining coverage and confidence

- Mixed matching outcomes and the details of repeated reasons remain underspecified. The oracle rejects mixed decision/reason sets and scenarios assert the independently defined ordering and stop behavior.
- The accepted-prefix model leaves gaps, dropped events and conflict validation to explicitly scheduled HTTP cases. Small real-time margins still require a stable loopback environment. Arrival regressions under packet loss and deployed network conditions were outside this run.
- The grammar is open-ended. There are many possible subject and grouping paraphrases, cross-feature combinations, and additional limits around simultaneous verdict/update waves. Text identifiers, locale-sensitive strings, numeric extremes and invalid object shapes have representative examples rather than exhaustive enumeration.
- The new reservation traces guarantee a few rare interactions. The wide random stream still uses a small family of ASTs, biased timestamps, stable identities, and small cohorts. Mutating the engine's comparisons and feature lookups gives more evidence about evaluator and ledger behavior than about semantic parsing of arbitrary spoken text. The suite also has no coverage claim for hidden grader branching, long-running restarts or remote latency.

Confidence is high for the reproduced contract cases and the specific fault classes exercised by the mutation profiles. Confidence is narrower for hidden English wording, combined features the fixtures do not exercise, and timing on deployed infrastructure.
