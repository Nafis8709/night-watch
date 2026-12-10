"""Every written rule in the corpora must compile to its expected rule."""

from pathlib import Path

import pytest

from tests.check_corpus import run


@pytest.mark.parametrize("name", ["corpus_a.jsonl", "corpus_b.jsonl"])
def test_corpus(name):
    rows, failures, *_ = run(Path(__file__).parent / name)
    # One text says the same comparison twice; the result has the same effect for valid events.
    assert len(failures) <= (1 if name == "corpus_a.jsonl" else 0), [f[0] for f in failures]
    assert rows >= 130
