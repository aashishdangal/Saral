# Retrieval scores

**Caveat: the verdict sets are model-judged and NOT human-verified.** Treat every number as an estimate until a person has checked the marks.

Modes scored (file order): vector. Constants: RRF_K=None, FUSE_FETCH=None, k=5. Scored questions: 20 of 21 (`not-in-corpus` excluded). Only `r` counts as relevant; `p` does not.

## Coverage (top-5 hits with a mark)

- vector: 92/100 top-5 hits marked (92.0%) -- **8 UNMARKED, 3 question(s) with no r are undetermined; every number for this mode is INCOMPLETE**

## Headline

| group | mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|---|
| baseline 014b | vector | 9/20 | 5/20 | n/a |
| all | vector | 9/20* | 5/20* | 0.327* |
| lang ne | vector | 5/9* | 3/9* | 0.426* |
| lang rn | vector | 2/5* | 1/5* | 0.240* |
| lang en | vector | 2/6* | 1/6* | 0.250* |

`*` = INCOMPLETE: computed over partly-unjudged hits; do not compare to any baseline.

## Consistency with 014b (vector)

This run's vector hit@5 = 9/20 (014b: 9/20), precision@1 = 5/20 (014b: 5/20). Reproduces: **yes**.

## Against the vector baseline (question ids with an r in the top 5)

