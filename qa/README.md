# Night Watch judge QA

Read the [test report](TEST_REPORT.md), [bug report](BUG_REPORT.md), [specification checklist](SPEC_CHECKLIST.md) and [test plan](TEST_PLAN.md).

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

The current commit has known regressions, so a complete QA run reports failures. Each mismatch includes a path with the HTTP delivery schedule, structured rules, expected statuses and bodies, and observed differences. `QA_ARTIFACTS` changes the output directory for pytest failures and generated sessions. The Night 0 replay always saves `qa/failures/night0-results.json`.

## Persist, replay and reduce fixtures

```bash
.venv/bin/python -m qa.generators.synthetic --seed 42 --nights 4 --count 60 --output /tmp/night-watch-cases
.venv/bin/python -m qa.replay /tmp/night-watch-cases/seed-42-n60.json
.venv/bin/python -m qa.replay qa/failures/builtin-counterparty.first_seen_days.min.json
.venv/bin/python -m qa.minimize qa/failures/observed/builtin-counterparty.first_seen_days.json \
  --seq 4 --field decision --output /tmp/night-watch-minimized.json
```

A fixture is a JSON object with ordered `batches`. Each batch contains concurrent deliveries with optional real-time offsets. Each delivery has `event` and independently computed `expected` status/body. Replays replace the fixture session ID with a new one. The sequential reducer recomputes outputs after removing events and renumbering, with verdict references adjusted. Using `--sequential` at generation time produces the input format for that reducer. Timing regressions have hand-reduced schedules.

## Bounded stress and deployment

```bash
.venv/bin/python -m qa.benchmarks.stress --depths 100 1000 5000 15000 --sessions 1 30 150 --width 30
BASE_URL=https://your-authorized-host.example .venv/bin/python -m qa.night0
BASE_URL=https://your-authorized-host.example .venv/bin/python -m pytest -q qa/tests/test_functional.py
```

For Linux server RSS, add `--pid` with the PID printed by the local Uvicorn process. Keep the timeout boundary test on loopback when assessing timing precisely. The benchmark accepts loopback URLs. HTTPS tests use normal certificate verification.
