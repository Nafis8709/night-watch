# Night Watch judge QA

Read the [independent QA review](QA_REVIEW.md), [test report](TEST_REPORT.md), [bug report](BUG_REPORT.md), [specification checklist](SPEC_CHECKLIST.md) and [test plan](TEST_PLAN.md).

Run commands from the repository root. Create the environment and start the server in one terminal.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt -r qa/requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --workers 1 --no-access-log --timeout-keep-alive 75
```

Run the checks in another terminal. Set `NIGHT0` explicitly if the organizer's file is outside the default sibling workspace path.

```bash
export BASE_URL=http://127.0.0.1:8765
export NIGHT0=../RUET_AI_Hackathon/spec/Night_Watch_Night_0.json
env -u BASE_URL .venv/bin/python -m pytest -q tests
.venv/bin/python -m pytest -q tests
.venv/bin/python -m qa.night0
.venv/bin/python -m pytest -q qa/tests
.venv/bin/python -m pytest -q qa/tests/test_functional.py
.venv/bin/python -m pytest -q qa/tests/test_concurrency.py
QA_SAVE_PROPERTIES=1 .venv/bin/python -m pytest -q qa/tests/test_synthetic.py
```

The current commit has known regressions, so a complete QA run reports failures. Each mismatch includes a path with the HTTP delivery schedule, structured rules, expected statuses and bodies, and observed differences. `QA_ARTIFACTS` changes the output directory for pytest failures and generated sessions. The default output directory is `/tmp/night-watch-qa`. Night 0 saves `night0-results.json` there. Archived evidence stays under `qa/failures/`.

To exercise compilation recovery with deliberately invalid English, run `QA_TEST_COMPILATION_FAILURE=1 .venv/bin/python -m pytest -q qa/tests/test_functional.py -k exploratory_compilation_fallback`. The organizer guarantees valid spoken rules.

Run `.venv/bin/python -m qa.mutations.run --output /tmp/night-watch-mutants` to run the focused fault matrix in temporary service copies. The output directory must be new.

## Persist, replay and reduce fixtures

```bash
.venv/bin/python -m qa.generators.synthetic --seed 42 --nights 4 --count 60 --output /tmp/night-watch-cases
.venv/bin/python -m qa.replay /tmp/night-watch-cases/seed-42-n60.json
.venv/bin/python -m qa.replay qa/failures/builtin-counterparty.first_seen_days.min.json
.venv/bin/python -m qa.minimize qa/failures/observed/builtin-counterparty.first_seen_days.json \
  --seq 4 --field decision --output /tmp/night-watch-minimized.json
```

A fixture is a JSON object with ordered `batches`. Each batch contains concurrent deliveries with optional real-time offsets. Each delivery has `event` and independently computed `expected` status/body. Replays replace the fixture session ID with a new one. The sequential reducer recomputes outputs after removing events and renumbering. It preserves earlier verdict targets and the selected mismatch’s expected value and compared statuses. Using `--sequential` at generation time produces the input format for that reducer. Timing regressions have hand-reduced schedules.

## Bounded stress and deployment

```bash
.venv/bin/python -m qa.benchmarks.stress --depths 100 1000 5000 15000 --sessions 1 30 150 --width 30
BASE_URL=https://your-authorized-host.example .venv/bin/python -m qa.night0
BASE_URL=https://your-authorized-host.example .venv/bin/python -m pytest -q qa/tests/test_functional.py
```

For Linux server RSS, add `--pid` with the PID printed by the local Uvicorn process. Keep the timeout boundary test on loopback when assessing timing precisely. The benchmark accepts loopback URLs. HTTPS tests use normal certificate verification.

## Competition-style simulation

See the [adversarial run report](ADVERSARIAL_RUN.md) for measured results and minimized failures.

```bash
BASE_URL=http://127.0.0.1:8765 .venv/bin/python -m qa.judge \
  --seed 20261210 --nights 1000 --output /tmp/night-watch-adversarial
```

The runner adds generated nights to the fixed corpus and Night 0. It caps overlapping request waves at 30 by reserving capacity for each night's widest batch. Seeded cases mix random traffic with reverse-order ledger and freeze sequences, typed grouping, exact history limits, and INTERNAL hold capture and release. It saves every input and expected answer in `cases.jsonl.gz`, outcomes in `results.json`, and standalone replay files in `failures/`. Use a fresh output directory for each run. `--generated-only` skips the fixed corpus. Add `--rule-edges` to concentrate on undefined history features and deeply grouped typed comparisons.

```bash
BASE_URL=http://127.0.0.1:8765 .venv/bin/python -m qa.replay /tmp/night-watch-adversarial/failures/CASE.json
```

The bulk run uses loopback and the documented late-copy schedule. The stricter NW-001 deadline probe is still available in `qa/tests/test_concurrency.py`. Mismatch totals compare replies with the independent reference history, so one early decision can cause later balance differences.
