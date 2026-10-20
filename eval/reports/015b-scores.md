# 015b hybrid retrieval scores

**Caveat: both verdict sets (014b and 015b) are model-judged and NOT human-verified.** Treat every number as an estimate until a person has checked the marks.

Constants this result depends on: RRF_K=60, FUSE_FETCH=30, k=5, model BAAI/bge-m3 @ 5617a9f6. Scored questions: 20 of 21 (`not-in-corpus` excluded). Only `r` counts as relevant; `p` does not.

## Reading

- Fusion is not better than vector-only (20-question result, model-judged): hit@5 down 9/20 -> 7/20, precision@1 unchanged 5/20 -> 5/20, MRR@5 down 0.327 -> 0.292. Keyword alone: hit@5 6/20, precision@1 3/20, MRR@5 0.202.
- Fusion lost 3 question(s) vector had (q02, q07, q14) and rescued 1 (q01).
- The result depends on RRF_K and FUSE_FETCH (values in the report header). At RRF_K=60 / FUSE_FETCH=30 every chunk found by both legs outranks every single-leg chunk, so the fused top 5 is mostly 'where the legs agree'; changing either constant changes the numbers. Nothing was tuned here.

## Coverage (top-5 hits with a mark)

- vector: 100/100 top-5 hits marked (100.0%)
- keyword: 95/95 top-5 hits marked (100.0%)
- fused: 100/100 top-5 hits marked (100.0%)

## Headline

| group | mode | hit@5 | precision@1 | MRR@5 |
|---|---|---|---|---|
| baseline 014b | vector | 9/20 | 5/20 | n/a |
| all | vector | 9/20 | 5/20 | 0.327 |
| all | keyword | 6/20 | 3/20 | 0.202 |
| all | fused | 7/20 | 5/20 | 0.292 |
| lang ne | vector | 5/9 | 3/9 | 0.426 |
| lang ne | keyword | 4/9 | 1/9 | 0.226 |
| lang ne | fused | 5/9 | 3/9 | 0.426 |
| lang rn | vector | 2/5 | 1/5 | 0.240 |
| lang rn | keyword | 1/5 | 1/5 | 0.200 |
| lang rn | fused | 1/5 | 1/5 | 0.200 |
| lang en | vector | 2/6 | 1/6 | 0.250 |
| lang en | keyword | 1/6 | 1/6 | 0.167 |
| lang en | fused | 1/6 | 1/6 | 0.167 |

## Consistency with 014b (vector)

This run's vector hit@5 = 9/20 (014b: 9/20), precision@1 = 5/20 (014b: 5/20). Reproduces: **yes**.
Questions whose vector top-5 set differs from the set 014b judged: 4 (q09, q11, q17, q18). 014b used k=5 (ef_search 40); this run fetched 30 (ef_search 60), so small differences are legitimate. Not corrected.

## Regressions and rescues

- vector has an r in top 5, fused does not (3): q02, q07, q14
- fused has an r, vector does not (1): q01

## Rank-1 displacement (vector rank-1 mark -> fused rank-1 mark)

`-` no hits, `?` unjudged.

| question | vector | fused |
|---|---|---|
| q01 | p | p |
| q02 | p | p |
| q03 | r | p (changed) |
| q04 | r | r |
| q05 | p | r (changed) |
| q06 | p | p |
| q07 | p | p |
| q08 | n | n |
| q09 | n | n |
| q10 | r | r |
| q11 | n | p (changed) |
| q12 | n | n |
| q13 | p | n (changed) |
| q14 | r | p (changed) |
| q15 | n | r (changed) |
| q16 | n | n |
| q17 | p | n (changed) |
| q18 | n | n |
| q19 | r | r |
| q20 | n | p (changed) |

Transitions: n->n: 5, n->p: 2, n->r: 1, p->n: 2, p->p: 4, p->r: 1, r->p: 2, r->r: 3

## Where the relevant (`r`) chunks went

Rank in each list (vector/keyword are 30 deep, fused is 5 deep; `-` = absent).

| question | vector | keyword | fused | chunk |
|---|---|---|---|---|
| q01 | 7 | 19 | 3 | https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B5%E0%A4%#536 |
| q02 | 3 | - | - | https://giwmscdnone.gov.np/media/files/Citizen-Charter_pu61y#2 |
| q03 | 5 | - | - | https://verification1.nepalpassport.gov.np/uploads/2081_aa98#3 |
| q03 | 1 | 24 | 2 | https://verification1.nepalpassport.gov.np/uploads/Ll_LV_75m#12 |
| q04 | 1 | 3 | 1 | https://dofe.gov.np/pages/public-important#0 |
| q04 | 24 | 5 | 5 | https://dofe.gov.np/pages/public-important#2 |
| q04 | 3 | - | - | https://giwmscdnone.gov.np/media/pdf_upload/Document_2019010#25 |
| q05 | 2 | 1 | 1 | https://ssf.gov.np/images/news/17655918798529_%E0%A4%AF%E0%A#19 |
| q06 | 13 | 2 | - | https://ird.gov.np/faq/#94 |
| q07 | 5 | - | - | https://verification1.nepalpassport.gov.np/uploads/Ll_LV_75m#13 |
| q10 | 2 | - | 3 | https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%B8%E0%A5%#2 |
| q10 | 1 | - | 1 | https://giwmscdnone.gov.np/media/pdf_upload/Image_013_merged#2 |
| q10 | - | 4 | - | https://ird.gov.np/content/13668/taxpayer-service-and-regist#0 |
| q10 | - | 3 | - | https://ird.gov.np/faq/#94 |
| q10 | - | 1 | 2 | https://ird.gov.np/faq/#112 |
| q14 | 4 | 20 | - | https://immigration.gov.np/visa-fees-and-documents#0 |
| q14 | 1 | 16 | - | https://immigration.gov.np/visa-information#1 |
| q15 | 2 | 1 | 1 | https://giwmscdnone.gov.np/media/files/Protocol%20and%20Cons#36 |
| q17 | - | 5 | - | https://giwmscdnone.gov.np/media/files/%E0%A4%8F%E0%A4%95%E0#638 |
| q19 | 1 | - | 1 | https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%9C%E0%A4%#0 |
| q19 | 2 | - | 3 | https://giwmscdnone.gov.np/media/pdf_upload/%E0%A4%AA%E0%A4%#11 |
| q19 | 4 | - | - | https://giwmscdnone.gov.np/media/pdf_upload/Annual_2079_80_f#393 |

**7 r chunk(s) sat in vector's top 5 but were pushed out of the fused top 5**: q02, q03, q04, q07, q14, q19.

## Keyword contribution (fused top-5 entries by source leg)

| source | entries | r | p | n | unmarked |
|---|---|---|---|---|---|
| keyword-only | 15 | 1 | 2 | 12 | 0 |
| vector-only | 19 | 4 | 4 | 11 | 0 |
| both | 66 | 6 | 32 | 28 | 0 |

## Overlap vs outcome (hit@5 by number of chunks both legs returned)

| overlap | questions | vector | keyword | fused |
|---|---|---|---|---|
| 0 | 4 | 2/4 | 1/4 | 2/4 |
| 1-4 | 5 | 1/5 | 1/5 | 0/5 |
| 5+ | 11 | 6/11 | 4/11 | 5/11 |
