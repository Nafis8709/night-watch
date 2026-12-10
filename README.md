# Night Watch

Real-time fraud rule engine for Byte City Bank: Mission 01 of the Byte City AI Hackathon, RUET CSE Fest 2K27.

The service receives the events of many simulated banking nights, puts each night back in order, keeps every balance, turns the risk desk's spoken English rules into exact rules, and answers each event once.

**Live service:** https://night-watch-production-ea41a725.up.railway.app

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{"status":"ok"}` |
| POST | `/decide` | One event in, one decision out |

## Run it

Python 3.14 is required.

```
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt      # Windows: .venv\Scripts\pip
.venv/bin/uvicorn app.main:app --port 8000         # Windows: .venv\Scripts\uvicorn
```

Or with Docker:

```
docker build -t night-watch .
docker run -p 8000:8000 night-watch
```

Try it:

```
curl http://localhost:8000/health
```

## Test it

```
python -m pytest -q                                   # in process
BASE_URL=http://localhost:8000 python -m pytest -q    # against a running server
python -m tests.check_corpus -v 10                    # spoken rules that compile wrongly
```

`qa/` holds a second suite, written independently from the statement with its own reference model: see [qa/README.md](qa/README.md), and [qa/RESOLUTION.md](qa/RESOLUTION.md) for what came of its findings.

Set `NIGHT0` to the path of the organisers' practice night to replay it as well. That file is not in this repository.

## How it works

1. **Validation** (`app/validation.py`): a schema table per event type; every error has the status and code of the contract.
2. **Ordering** (`app/night.py`): each session has one queue and one runner, so events of a night are processed strictly by `seq`, however they arrive. A missing `seq` is given up after the gap timeout. Duplicates get the stored first answer.
3. **Rule compiler** (`app/compiler/`): a hand-written parser. It takes the outcome out of the text, cuts the rest into comparisons, links each one to a keyword, and rebuilds the nesting of "both", "either" and lists. It was measured on more than 1,200 practice rule texts (`tests/corpus_*.jsonl`). No AI service is called at run time, so compiling takes milliseconds and gives the same result every time.
4. **Rule engine** (`app/rules.py`): evaluates compiled rules with strict types and the official meaning of missing facts.
5. **Keywords** (`app/keywords.py`): every feature of the keyword table as one line of data, computed from the night's history.
6. **Ledger** (`app/night.py`): balances, holds, hourly analyst capacity, freezes and verdicts.

State is kept in memory, per session, in a single process. Run exactly one worker; a restart forgets the nights in progress.

Choices made where the statement leaves room are listed as assumptions in [SPEC.md](SPEC.md).

## Tech stack

Python 3.14, Starlette, Uvicorn, Docker, hosted on Railway.

## AI tools used

- **Claude Code** (Anthropic, Claude Opus 5.5): design, code, tests, the practice rule texts and review, directed by the team.
- **Codex** (OpenAI): the independent QA suite and its reports in `qa/`, directed by the team.

## Credits

- [Starlette](https://www.starlette.io/) and [Uvicorn](https://www.uvicorn.org/) (BSD-3-Clause): web framework and server
- [HTTPX](https://www.python-httpx.org/) (BSD-3-Clause), [pytest](https://pytest.org/) (MIT), [Hypothesis](https://hypothesis.works/) (MPL-2.0) and [Ruff](https://docs.astral.sh/ruff/) (MIT): tests and code quality
- Problem statement, rule language and practice night: Byte City AI Hackathon, Department of CSE, RUET
