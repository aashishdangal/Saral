# 017 URL-scored retrieval (alias, k=5)

mode=alias k=5: 47 scored, 0 unlabelled, 19 not-in-corpus | hit@5 27/47 (0.574) | p@1 16/47 (0.340) | MRR@5 0.436 | diversity: mean max-per-doc 2.45, crowded 23/66

| group | result |
|---|---|
| overall | hit@5 27/47 (0.574) | p@1 16/47 (0.340) | MRR@5 0.436 |
| lang en | hit@5 10/16 (0.625) | p@1 5/16 (0.312) | MRR@5 0.450 |
| lang ne | hit@5 12/15 (0.800) | p@1 8/15 (0.533) | MRR@5 0.636 |
| lang rn | hit@5 5/16 (0.312) | p@1 3/16 (0.188) | MRR@5 0.234 |
| split holdout | hit@5 10/22 (0.455) | p@1 8/22 (0.364) | MRR@5 0.409 |
| split tune | hit@5 17/25 (0.680) | p@1 8/25 (0.320) | MRR@5 0.459 |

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
- q57: 0.5174
- q59: 0.5937
- q60: 0.4424
- q61: 0.5352
- q66: 0.5482
