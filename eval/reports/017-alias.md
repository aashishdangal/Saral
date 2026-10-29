# 017 URL-scored retrieval (alias, k=5)

mode=alias k=5: 47 scored, 0 unlabelled, 19 not-in-corpus | hit@5 27/47 (0.574) | p@1 15/47 (0.319) | MRR@5 0.425 | diversity: mean max-per-doc 2.35, crowded 19/66

| group | result |
|---|---|
| overall | hit@5 27/47 (0.574) | p@1 15/47 (0.319) | MRR@5 0.425 |
| lang en | hit@5 10/16 (0.625) | p@1 4/16 (0.250) | MRR@5 0.419 |
| lang ne | hit@5 12/15 (0.800) | p@1 8/15 (0.533) | MRR@5 0.636 |
| lang rn | hit@5 5/16 (0.312) | p@1 3/16 (0.188) | MRR@5 0.234 |
| split holdout | hit@5 10/22 (0.455) | p@1 7/22 (0.318) | MRR@5 0.386 |
| split tune | hit@5 17/25 (0.680) | p@1 8/25 (0.320) | MRR@5 0.459 |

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
- q57: 0.5174
- q59: 0.5937
- q60: 0.4801
- q61: 0.5352
- q66: 0.5482
