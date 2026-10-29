"""Reciprocal rank fusion (RRF) of several ranked result lists (step 015b-2).

NEW CONCEPT: why fuse by rank position. Vector search scores are cosine similarities (0..1);
keyword search scores are ts_rank values (tiny, unbounded, no IDF or length weighting). The two
scales share no meaning, so adding or averaging them is meaningless. RRF sidesteps calibration
entirely: every list contributes 1 / (rrf_k + rank) for each chunk it returned, where rank is
the chunk's 1-based POSITION in that list, whatever the raw scores were.

Agreement between lists is rewarded, but only at bounded depth. At FUSE_FETCH=30 and RRF_K=60
a chunk found by both lists always outranks one found by a single list (worst both-lists
2/90 = 0.0222 beats best single-list 1/61 = 0.0164). That follows from these constants, not
from RRF itself: at depth 100 a both-lists pair at ranks 100/100 scores 2/160 = 0.0125 and
loses to a single-list rank 1. So the fused top-5 is mostly a statement about where the two
legs agree.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # annotation only: rag.search imports this module, so a real import would loop
    from rag.search import Hit

RRF_K = 60  # the standard constant; larger = flatter, less weight on the very top ranks
FUSE_FETCH = 30  # per-leg fetch before cutting to k: fusion can only reorder what it is given


def fusion_key(hit: Hit) -> tuple[str, int]:
    """Identity of a chunk across legs.

    Never chunk_id: chunks.id is an identity column that renumbers on every load_chunks
    reload, so a list keyed on it would silently stop merging after a reload.
    eval/verdicts/014b-model.json is keyed the same way, deliberately."""
    return (hit.source_url, hit.chunk_index)


@dataclass(frozen=True)
class FusedHit:
    # The Hit from the leg where the chunk ranked best (ties: the first leg in the mapping).
    # Its .score is a leftover from that ONE leg (cosine or ts_rank) and is meaningless to
    # compare across fused entries. rrf_score is the only ordering value.
    # EXCEPTION (017b-3): from fuse_max_score the field holds the chunk's best cosine
    # similarity, not an RRF sum. The name is kept so the report schema and the printers do
    # not change; the value is still "the ordering value", just on the cosine scale.
    hit: Hit
    rrf_score: float
    # leg name -> this chunk's 1-based rank in that leg. Absent legs did not return it, which
    # is how 015b-3 counts fused chunks that came ONLY from the keyword leg.
    ranks: dict[str, int]


def fuse_max_score(legs: Mapping[str, Sequence[Hit]], *, limit: int) -> list[FusedHit]:
    """Fuse VECTOR-ONLY legs by each chunk's best cosine similarity (step 017b-3).

    WHY not RRF here: every alias-variant leg is the same model scoring the same chunks, so
    their cosine scores are directly comparable and one leg's strong match should count.
    RRF's agreement bias (015b-3) is right for unlike legs (vector vs keyword) but buries a
    chunk that a single good variant ranks first while several variants rank others
    mediocrely. Never pass keyword legs: ts_rank is not on the cosine scale.

    Result shape matches fuse(): rrf_score holds the best cosine (see FusedHit), ranks holds
    the chunk's rank in every leg that returned it, hit is the Hit from the leg with the
    highest score. Ties: the chunk's rank in its best-scoring leg (lower first), then earlier
    leg, then (source_url, chunk_index)."""
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit!r}")

    # key -> (score, rank, leg order, Hit) of the best occurrence
    best: dict[tuple[str, int], tuple[float, int, int, Hit]] = {}
    ranks: dict[tuple[str, int], dict[str, int]] = {}
    for leg_no, (name, hits) in enumerate(legs.items()):
        seen: set[tuple[str, int]] = set()
        for rank, hit in enumerate(hits, start=1):
            key = fusion_key(hit)
            if key in seen:
                raise ValueError(f"leg {name!r} contains {key!r} more than once")
            seen.add(key)
            ranks.setdefault(key, {})[name] = rank
            cur = best.get(key)
            # Strict ">": on an equal score the earlier leg keeps the Hit.
            if cur is None or hit.score > cur[0]:
                best[key] = (hit.score, rank, leg_no, hit)

    def order(key: tuple[str, int]):
        score, rank, leg_no, _ = best[key]
        return (-score, rank, leg_no, key[0], key[1])

    return [
        FusedHit(hit=best[key][3], rrf_score=best[key][0], ranks=ranks[key])
        for key in sorted(best, key=order)[:limit]
    ]


def fuse(
    legs: Mapping[str, Sequence[Hit]], *, limit: int, rrf_k: int = RRF_K
) -> list[FusedHit]:
    """Fuse named ranked lists (each best first) into one list of at most `limit` entries.

    An empty leg contributes nothing, so with one non-empty leg the output order equals that
    leg's order (each leg's contributions strictly decrease with rank). That is the degrade
    to vector-only when keyword term selection yields no terms."""
    if limit < 1:
        raise ValueError(f"limit must be at least 1, got {limit!r}")
    if rrf_k <= 0:
        raise ValueError(f"rrf_k must be positive, got {rrf_k!r}")

    # key -> [contributions, ranks by leg, (best_rank, best Hit)]
    terms: dict[tuple[str, int], list[float]] = {}
    ranks: dict[tuple[str, int], dict[str, int]] = {}
    best: dict[tuple[str, int], tuple[int, Hit]] = {}

    for name, hits in legs.items():
        seen: set[tuple[str, int]] = set()
        for rank, hit in enumerate(hits, start=1):
            key = fusion_key(hit)
            if key in seen:  # would be counted twice and inflate the chunk
                raise ValueError(f"leg {name!r} contains {key!r} more than once")
            seen.add(key)
            terms.setdefault(key, []).append(1.0 / (rrf_k + rank))
            ranks.setdefault(key, {})[name] = rank
            # Strict "<": on a rank tie the earlier leg (mapping order) keeps its Hit.
            if key not in best or rank < best[key][0]:
                best[key] = (rank, hit)

    def order(key: tuple[str, int]):
        # INVARIANT: never read hit.score here (not for ordering, not for tie-breaks). It is
        # cosine in one leg and ts_rank in another; using it would reintroduce the
        # calibration problem RRF exists to avoid.
        return (-math.fsum(terms[key]), best[key][0], key[0], key[1])

    # Sort on a total order, not dict order, so the result is reproducible. fsum is exact
    # regardless of the order contributions were added, so reordering legs cannot flip a tie.
    return [
        FusedHit(hit=best[key][1], rrf_score=math.fsum(terms[key]), ranks=ranks[key])
        for key in sorted(terms, key=order)[:limit]
    ]
