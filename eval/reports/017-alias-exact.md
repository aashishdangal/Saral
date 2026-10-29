# 017 URL-scored retrieval (alias, k=5)

mode=alias k=5: 47 scored, 0 unlabelled, 19 not-in-corpus | hit@5 30/47 (0.638) | p@1 18/47 (0.383) | MRR@5 0.494 | diversity: mean max-per-doc 2.27, crowded 19/66

| group | result |
|---|---|
| overall | hit@5 30/47 (0.638) | p@1 18/47 (0.383) | MRR@5 0.494 |
| lang en | hit@5 10/16 (0.625) | p@1 5/16 (0.312) | MRR@5 0.469 |
| lang ne | hit@5 12/15 (0.800) | p@1 8/15 (0.533) | MRR@5 0.636 |
| lang rn | hit@5 8/16 (0.500) | p@1 5/16 (0.312) | MRR@5 0.385 |
| split holdout | hit@5 11/22 (0.500) | p@1 9/22 (0.409) | MRR@5 0.455 |
| split tune | hit@5 19/25 (0.760) | p@1 9/25 (0.360) | MRR@5 0.528 |

Unlabelled (0): none

not-in-corpus top-1 scores (should be weak):
- q02: 0.703
- q15: 0.7245
- q21: 0.5476
- q40: 0.6076
- q41: 0.576
- q42: 0.509
- q43: 0.6496
- q44: 0.629
- q45: 0.6186
- q47: 0.7045
- q50: 0.666
- q52: 0.578
- q53: 0.5558
- q54: 0.4584
- q57: 0.5625
- q59: 0.6078
- q60: 0.4801
- q61: 0.5352
- q66: 0.5482
