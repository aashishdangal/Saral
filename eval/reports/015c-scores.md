# Retrieval scores

**Caveat: the verdict sets are model-judged and NOT human-verified.** Treat every number as an estimate until a person has checked the marks.

Modes scored (file order): vector, alias_vector, alias_hybrid. Constants: RRF_K=60, FUSE_FETCH=30, k=5. Scored questions: 20 of 21 (`not-in-corpus` excluded). Only `r` counts as relevant; `p` does not.

## Coverage (top-5 hits with a mark)

- vector: 100/100 top-5 hits marked (100.0%)
- alias_vector: 100/100 top-5 hits marked (100.0%)
- alias_hybrid: 100/100 top-5 hits marked (100.0%)

## Headline

| group | mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|---|
| baseline 014b | vector | 9/20 | 5/20 | n/a |
| all | vector | 9/20 | 5/20 | 0.327 |
| all | alias_vector | 10/20 | 6/20 | 0.375 |
| all | alias_hybrid | 10/20 | 5/20 | 0.331 |
| lang ne | vector | 5/9 | 3/9 | 0.426 |
| lang ne | alias_vector | 5/9 | 3/9 | 0.426 |
| lang ne | alias_hybrid | 5/9 | 3/9 | 0.426 |
| lang rn | vector | 2/5 | 1/5 | 0.240 |
| lang rn | alias_vector | 3/5 | 2/5 | 0.467 |
| lang rn | alias_hybrid | 3/5 | 1/5 | 0.317 |
| lang en | vector | 2/6 | 1/6 | 0.250 |
| lang en | alias_vector | 2/6 | 1/6 | 0.222 |
| lang en | alias_hybrid | 2/6 | 1/6 | 0.200 |
| expanded (n_variants>1) | vector | 4/11 | 2/11 | 0.245 |
| expanded (n_variants>1) | alias_vector | 5/11 | 3/11 | 0.333 |
| expanded (n_variants>1) | alias_hybrid | 5/11 | 2/11 | 0.253 |

## Consistency with 014b (vector)

This run's vector hit@5 = 9/20 (014b: 9/20), precision@1 = 5/20 (014b: 5/20). Reproduces: **yes**.

## Against the vector baseline (question ids with an r in the top 5)

- alias_vector: gained 1 (q09); lost 0 (none)
- alias_hybrid: gained 2 (q01, q09); lost 1 (q02)
