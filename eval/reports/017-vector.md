# 017 URL-scored retrieval (vector, k=5)

mode=vector k=5: 47 scored, 0 unlabelled, 19 not-in-corpus | hit@5 22/47 (0.468) | p@1 11/47 (0.234) | MRR@5 0.334 | diversity: mean max-per-doc 2.36, crowded 21/66

| group | result |
|---|---|
| overall | hit@5 22/47 (0.468) | p@1 11/47 (0.234) | MRR@5 0.334 |
| lang en | hit@5 8/16 (0.500) | p@1 3/16 (0.188) | MRR@5 0.333 |
| lang ne | hit@5 12/15 (0.800) | p@1 8/15 (0.533) | MRR@5 0.636 |
| lang rn | hit@5 2/16 (0.125) | p@1 0/16 (0.000) | MRR@5 0.052 |
| split holdout | hit@5 8/22 (0.364) | p@1 6/22 (0.273) | MRR@5 0.318 |
| split tune | hit@5 14/25 (0.560) | p@1 5/25 (0.200) | MRR@5 0.348 |

Unlabelled (0): none

not-in-corpus top-1 scores (should be weak):
- q02: 0.703
- q15: 0.7245
- q21: 0.5476
- q40: 0.6076
- q41: 0.5717
- q42: 0.4844
- q43: 0.6496
- q44: 0.629
- q45: 0.6186
- q47: 0.6626
- q50: 0.6407
- q52: 0.5699
- q53: 0.5558
- q54: 0.4584
- q57: 0.488
- q59: 0.5937
- q60: 0.4424
- q61: 0.5
- q66: 0.5482
