# eval

Test question sets and evaluation scripts for retrieval and answer quality.

Belongs here: questions with expected sources, scoring scripts.
Does not belong here: unit tests (use `tests/`).

Retrieval baseline: `python -m eval.run_retrieval --k 5` writes `eval/reports/014b-baseline.md`, a worksheet with blank `- verdict:` lines for a human to fill in.
