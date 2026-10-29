"""Tests for rag/fuse.py (step 015b-2). Pure logic: no database, no model."""

import math
from datetime import date

import pytest

from rag.fuse import RRF_K, FusedHit, fuse, fuse_max_score, fusion_key
from rag.search import Hit


def mk(url, idx=0, *, cid=1, score=0.5):
    return Hit(cid, score, "t", url, None, date(2026, 1, 1), "office", None, None, None,
               False, None, idx, None)


def urls(fused):
    return [(f.hit.source_url, f.hit.chunk_index) for f in fused]


def test_fusion_ignores_score_scales():
    # Same ordering, wildly different scales (cosine ~0.54 vs ts_rank ~0.0001).
    vec = [mk("a", score=0.54), mk("b", score=0.53), mk("c", score=0.52)]
    kw = [mk("a", score=0.0001), mk("b", score=0.00009), mk("c", score=0.00001)]
    kw_big = [mk("a", score=9e9), mk("b", score=5.0), mk("c", score=1.0)]
    r1 = fuse({"vector": vec, "keyword": kw}, limit=3)
    r2 = fuse({"vector": vec, "keyword": kw_big}, limit=3)
    assert urls(r1) == urls(r2) == [("a", 0), ("b", 0), ("c", 0)]
    assert [f.rrf_score for f in r1] == [f.rrf_score for f in r2]


def test_fusion_ignores_scores_that_disagree_with_rank():
    # To prove a value is ignored it must DISAGREE with the right answer: here scores RISE as
    # rank worsens, so any sort or tie-break on hit.score would reverse the order.
    ranked = ["a", "b", "c"]
    vec = [mk(u, score=sc) for u, sc in zip(ranked, (0.1, 0.2, 0.3))]
    kw = [mk(u, score=sc) for u, sc in zip(ranked, (1e9, 1e6, 1.0))]
    flat = [mk(u, score=0.5) for u in ranked]
    anti = fuse({"vector": vec, "keyword": kw}, limit=3)
    base = fuse({"vector": flat, "keyword": flat}, limit=3)
    assert urls(anti) == urls(base) == [("a", 0), ("b", 0), ("c", 0)]
    assert [f.rrf_score for f in anti] == [f.rrf_score for f in base]
    # single leg with rising scores must still come out in list order (the degrade case)
    assert urls(fuse({"vector": vec}, limit=3)) == [("a", 0), ("b", 0), ("c", 0)]


def test_key_is_source_url_and_chunk_index_not_chunk_id():
    # After a reload the same chunk has a new chunks.id; it must still merge.
    out = fuse({"vector": [mk("a", 3, cid=10)], "keyword": [mk("a", 3, cid=9999)]}, limit=5)
    assert len(out) == 1 and out[0].ranks == {"vector": 1, "keyword": 1}
    assert fusion_key(mk("a", 3, cid=10)) == ("a", 3)


def test_same_url_different_chunk_index_does_not_merge():
    out = fuse({"vector": [mk("a", 0)], "keyword": [mk("a", 1)]}, limit=5)
    assert len(out) == 2 and all(len(f.ranks) == 1 for f in out)


def test_empty_keyword_leg_degrades_to_vector_order():
    vec = [mk("z"), mk("m"), mk("a"), mk("q")]  # deliberately not alphabetical
    out = fuse({"vector": vec, "keyword": []}, limit=4)
    assert urls(out) == [(h.source_url, h.chunk_index) for h in vec]
    assert fuse({"vector": [], "keyword": []}, limit=5) == []
    assert fuse({}, limit=5) == []


def test_arithmetic_on_a_worked_example():
    A, B, C, D = mk("A"), mk("B"), mk("C"), mk("D")
    out = fuse({"vector": [A, B, C], "keyword": [C, A, D]}, limit=10)
    k = RRF_K
    expected = {
        "A": 1 / (k + 1) + 1 / (k + 2),
        "C": 1 / (k + 3) + 1 / (k + 1),
        "B": 1 / (k + 2),
        "D": 1 / (k + 3),
    }
    # A (1+2) beats C (3+1) by a hair; then single-leg B (rank 2) over D (rank 3).
    assert [f.hit.source_url for f in out] == ["A", "C", "B", "D"]
    for f in out:
        assert math.isclose(f.rrf_score, expected[f.hit.source_url], rel_tol=1e-12)
    assert out[0].ranks == {"vector": 1, "keyword": 2}
    assert out[1].ranks == {"vector": 3, "keyword": 1}
    assert isinstance(out[0], FusedHit)


def test_chunk_in_both_legs_beats_single_leg_chunk_at_a_better_position():
    both = mk("both")
    vec = [mk("only_vec"), both]  # both is rank 2 here
    kw = [mk("only_kw"), both]  # and rank 2 here
    out = fuse({"vector": vec, "keyword": kw}, limit=3)
    assert out[0].hit.source_url == "both"


def test_best_ranked_leg_supplies_the_hit_and_vector_wins_ties():
    from_vec = mk("a", cid=1, score=0.9)
    from_kw = mk("a", cid=2, score=0.001)
    # keyword ranks it better (1 vs 2) -> keyword's Hit is kept
    out = fuse({"vector": [mk("x"), from_vec], "keyword": [from_kw]}, limit=5)
    assert next(f for f in out if f.hit.source_url == "a").hit is from_kw
    # equal rank -> first leg in mapping order
    out = fuse({"vector": [from_vec], "keyword": [from_kw]}, limit=5)
    assert out[0].hit is from_vec


def test_duplicate_key_in_one_leg_raises():
    with pytest.raises(ValueError, match="more than once"):
        fuse({"vector": [mk("a", 0, cid=1), mk("a", 0, cid=2)]}, limit=5)


@pytest.mark.parametrize("limit", [0, -3])
def test_bad_limit_raises(limit):
    with pytest.raises(ValueError):
        fuse({"vector": [mk("a")]}, limit=limit)


@pytest.mark.parametrize("rrf_k", [0, -1])
def test_bad_rrf_k_raises(rrf_k):
    with pytest.raises(ValueError):
        fuse({"vector": [mk("a")]}, limit=1, rrf_k=rrf_k)


def test_ties_resolve_by_best_rank_then_url_then_chunk_index():
    # rrf_k=1: rank 1 alone = 1/2; rank 3 in two legs = 1/4 + 1/4 = 1/2 exactly. A true tie.
    # Scores deliberately point AGAINST the documented tie-break (aaa highest, f2 lowest), so
    # a tie-break on hit.score would flip the result.
    top = mk("zzz", score=0.5)  # best rank 1, single leg
    twice = mk("aaa", score=0.9)  # best rank 3 in both legs
    f1, f2 = mk("f1"), mk("f2", score=0.1)
    out = fuse({"vector": [top, f1, twice], "keyword": [f2, mk("f3"), twice]}, limit=10, rrf_k=1)
    scores = {f.hit.source_url: f.rrf_score for f in out}
    assert scores["zzz"] == scores["aaa"] == 0.5
    order = [f.hit.source_url for f in out]
    # zzz and f2 are both rank-1 singles at 0.5 -> both before aaa (best rank 3) despite the url
    assert order.index("zzz") < order.index("aaa") and order.index("f2") < order.index("aaa")
    assert order.index("f2") < order.index("zzz")  # same score, same best rank -> url order


def test_tie_break_by_chunk_index_and_input_order_is_irrelevant():
    a0, a1, b0 = mk("a", 0), mk("a", 1), mk("b", 0)
    r1 = fuse({"vector": [b0, a1, a0], "keyword": [a0, a1, b0]}, limit=3)
    r2 = fuse({"keyword": [b0, a1, a0], "vector": [a0, a1, b0]}, limit=3)
    assert urls(r1) == urls(r2)
    # a0 and b0 are rank 1 + rank 3 (equal scores, best rank 1) -> url order; a1 is 2 + 2,
    # which scores slightly LOWER (1/x is convex), so it comes last
    assert urls(r1) == [("a", 0), ("b", 0), ("a", 1)]
    # single-leg all-tied: same score & rank across legs resolves by url, then chunk_index
    out = fuse({"vector": [mk("b", 0)], "keyword": [mk("a", 1)], "third": [mk("a", 0)]}, limit=3)
    assert urls(out) == [("a", 0), ("a", 1), ("b", 0)]


def test_limit_applies_after_fusion():
    # Ranked 25th in the vector leg but 1st in the keyword leg: must reach the top 5.
    target = mk("target")
    vec = [mk(f"v{i}") for i in range(24)] + [target]
    out = fuse({"vector": vec, "keyword": [target]}, limit=5)
    assert len(out) == 5 and out[0].hit.source_url == "target"


# --- max-score fusion (017b-3) ------------------------------------------------------------
def test_max_score_lone_strong_leg_beats_agreeing_mediocre_legs():
    a = [mk("lone", score=0.9), mk("x", score=0.5), mk("y", score=0.4)]
    b = [mk("p", score=0.6), mk("y", score=0.45), mk("x", score=0.44)]
    c = [mk("q", score=0.58), mk("x", score=0.46), mk("y", score=0.43)]
    legs = {"v0": a, "v1": b, "v2": c}
    assert urls(fuse(legs, limit=1)) != [("lone", 0)]  # RRF loses it
    out = fuse_max_score(legs, limit=3)
    assert urls(out)[0] == ("lone", 0)
    assert out[0].rrf_score == 0.9


def test_max_score_duplicates_keep_max_and_all_ranks():
    out = fuse_max_score(
        {"v0": [mk("a", score=0.5)], "v1": [mk("b", score=0.7), mk("a", score=0.8)]}, limit=5
    )
    assert urls(out) == [("a", 0), ("b", 0)]
    assert out[0].rrf_score == 0.8 and out[0].ranks == {"v0": 1, "v1": 2}
    assert out[0].hit.score == 0.8


def test_max_score_tie_break_is_deterministic():
    # equal score: better rank first, then earlier leg, then url/index
    legs = {"v0": [mk("z", score=0.5), mk("b", score=0.5)], "v1": [mk("a", score=0.5)]}
    assert urls(fuse_max_score(legs, limit=3)) == [("z", 0), ("a", 0), ("b", 0)]
    legs2 = {"v1": [mk("a", 1, score=0.5), mk("a", 0, score=0.5)]}
    assert urls(fuse_max_score(legs2, limit=3)) == [("a", 1), ("a", 0)]  # rank before key


def test_max_score_validates_and_handles_empty():
    assert fuse_max_score({}, limit=3) == []
    with pytest.raises(ValueError):
        fuse_max_score({"v": [mk("a")]}, limit=0)
    with pytest.raises(ValueError):
        fuse_max_score({"v": [mk("a"), mk("a", cid=2)]}, limit=3)
