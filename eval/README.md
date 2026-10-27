# eval

Test question sets and evaluation scripts for retrieval and answer quality.

Belongs here: questions with expected sources, scoring scripts.
Does not belong here: unit tests (use `tests/`).

Retrieval baseline: `python -m eval.run_retrieval --k 5` writes `eval/reports/014b-baseline.md`, a worksheet with blank `- verdict:` lines for a human to fill in.

URL-based scoring: `python -m eval.score_urls --mode vector --k 5` scores `eval/questions/eval.jsonl` by `expected_url_substrings` (no model judging; hit@k, p@1, MRR, diversity) and writes `eval/reports/017-<mode>.json` and `.md`; refuses to overwrite without `--force`.

Label provenance: the `expected_url_substrings` labels in `eval/questions/eval.jsonl` were proposed by the planner (model) on 2026-10-27 from title and text searches of the local DB plus pooled top-10 retrieval, and approved by the developer the same day. A hit counts as relevant when its URL contains a label, and every label is a full stored `source_url`. The OCR'd passport FAQ `...bf018aaf5a.pdf` was deliberately NOT labelled for passport questions, because it describes the older Machine Readable Passport process. Labels drawn partly from retrieval output can miss sources that retrieval never surfaces, so a document that is not labelled is not proven irrelevant.
