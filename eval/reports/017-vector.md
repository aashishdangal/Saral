# 017 URL-scored retrieval (vector, k=5)

mode=vector k=5: 47 scored, 0 unlabelled, 19 not-in-corpus | hit@5 23/47 (0.489) | p@1 12/47 (0.255) | MRR@5 0.355 | diversity: mean max-per-doc 2.52, crowded 22/66

| group | result |
|---|---|
| overall | hit@5 23/47 (0.489) | p@1 12/47 (0.255) | MRR@5 0.355 |
| lang en | hit@5 8/16 (0.500) | p@1 3/16 (0.188) | MRR@5 0.333 |
| lang ne | hit@5 12/15 (0.800) | p@1 8/15 (0.533) | MRR@5 0.636 |
| lang rn | hit@5 3/16 (0.188) | p@1 1/16 (0.062) | MRR@5 0.115 |
| split holdout | hit@5 8/22 (0.364) | p@1 6/22 (0.273) | MRR@5 0.318 |
| split tune | hit@5 15/25 (0.600) | p@1 6/25 (0.240) | MRR@5 0.388 |

Unlabelled (0): none

not-in-corpus top-1 scores (should be weak):
- q02: 0.703
- q15: 0.7245
- q21: 0.5476
- q40: 0.6076
- q41: 0.5717
- q42: 0.4998
- q43: 0.6496
- q44: 0.629
- q45: 0.6186
- q47: 0.6626
- q50: 0.6407
- q52: 0.5699
- q53: 0.5472
- q54: 0.4574
- q57: 0.523
- q59: 0.5937
- q60: 0.4801
- q61: 0.5
- q66: 0.5482
