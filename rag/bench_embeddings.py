"""Benchmark and sanity-check an embedding backend.

Run: python -m rag.bench_embeddings [backend]

Prints speed numbers (so we can decide whether CPU is good enough) and PASS/FAIL
correctness checks. Exit code 0 only if every check passes.

All sample sentences are deliberately generic: no fees, office names, or procedures.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

from rag.embeddings import EMBEDDING_DIM, cosine, get_backend, l2_norm

# (Nepali, English translation, unrelated English sentence)
CROSS_LINGUAL_PAIRS = [
    ("पासपोर्ट विदेश यात्रा गर्नका लागि चाहिने यात्रा कागजात हो।",
     "A passport is a travel document needed to travel abroad.",
     "The football match ended in a draw last night."),
    ("नागरिकता प्रमाणपत्र नेपाली नागरिक हुनुको प्रमाण हो।",
     "A citizenship certificate is proof of being a citizen of Nepal.",
     "Bananas are rich in potassium."),
    ("म आफ्नो काम पूरा गर्न सरकारी कार्यालय जाँदैछु।",
     "I am going to a government office to get my work done.",
     "The river flows through a deep green valley."),
    ("सेवा लिनुअघि आवश्यक कागजातहरू तयार राख्नुहोस्।",
     "Keep the required documents ready before receiving a service.",
     "Children are playing cricket in the park."),
]

ROMAN_QUERY = "passport kasari banaune"
ROMAN_RELATED = [
    "पासपोर्ट विदेश यात्रा गर्नका लागि चाहिने यात्रा कागजात हो।",
    "पासपोर्ट कसरी बनाउने भन्ने जानकारी।",
]
# Hard negative: a different government *service* (citizenship), which is the distinction
# retrieval really needs. The passport text must outrank it.
ROMAN_HARD_NEGATIVE = "नागरिकता प्रमाणपत्र नेपाली नागरिक हुनुको प्रमाण हो।"
ROMAN_UNRELATED = [
    "आज मौसम धेरै राम्रो छ र आकाश सफा छ।",
    "फुटबल खेल हिजो राति बराबरीमा टुंगियो।",
]


class _PMC(ctypes.Structure):
    """PROCESS_MEMORY_COUNTERS from psapi.h."""

    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def peak_memory_mb() -> float | None:
    """Peak working set of this process in MB via the Windows API, or None elsewhere.

    Why ctypes: avoids adding psutil just for one number.
    """
    if sys.platform != "win32":
        return None
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = _PMC()
    counters.cb = ctypes.sizeof(_PMC)
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters),
                                      counters.cb):
        return None
    return counters.PeakWorkingSetSize / (1024 * 1024)


def build_texts(n: int) -> list[str]:
    """n short texts (reusing the sample sentences, made unique so nothing is cached)."""
    base = [p[0] for p in CROSS_LINGUAL_PAIRS] + [p[1] for p in CROSS_LINGUAL_PAIRS]
    return [f"{base[i % len(base)]} ({i})" for i in range(n)]


def report(ok: bool, label: str, detail: str = "") -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {label}" + (f" - {detail}" if detail else ""))
    return ok


THIN_MARGIN_FRACTION = 0.10


def margin_note(related: float, competitor: float, label: str) -> str:
    """Report the margin and a [WARN] line if it is thin. Informational only.

    The rule is relative (margin as a fraction of the related score), never an absolute
    cosine cutoff, because absolute cosine values are model-specific. PASS/FAIL stays
    driven by ordering alone.
    """
    margin = related - competitor
    line = f"    margin ({label}) = {margin:.3f} ({margin / related:.1%} of related score)"
    if margin < THIN_MARGIN_FRACTION * related:
        line += (f"\n    [WARN] {label}: ordering is correct but the margin is thin; this "
                 "comparison is not a reliable discriminator and belongs in the eval set.")
    return line


def main() -> int:
    backend = get_backend(sys.argv[1] if len(sys.argv) > 1 else None)
    n_texts = 96
    texts = build_texts(n_texts)
    avg_chars = sum(len(t) for t in texts) / n_texts
    avg_words = sum(len(t.split()) for t in texts) / n_texts

    # Warm-up so model loading time is not counted in throughput.
    t0 = time.perf_counter()
    backend.embed(["warm-up"])
    load_s = time.perf_counter() - t0

    start = time.perf_counter()
    vectors = backend.embed(texts)
    wall = time.perf_counter() - start

    # Honest second measurement: much longer texts, closer to real chunks.
    long_texts = [" ".join(build_texts(24)[i:i + 24]) + f" ({i})" for i in range(16)]
    long_words = sum(len(t.split()) for t in long_texts) / len(long_texts)
    t1 = time.perf_counter()
    backend.embed(long_texts)
    long_wall = time.perf_counter() - t1

    mem = peak_memory_mb()
    print("=== Performance ===")
    print(f"backend      : {backend.name}")
    print(f"device       : {backend.device}")
    print(f"model        : {backend.model_name}")
    print(f"texts        : {n_texts} (avg {avg_chars:.0f} chars, {avg_words:.1f} words each)")
    print(f"load+warmup  : {load_s:.1f} s (not included in throughput)")
    print(f"wall time    : {wall:.2f} s")
    print(f"texts/sec    : {n_texts / wall:.2f}")
    print("NOTE         : short texts only - real chunks are 200-500 tokens and will be "
          "substantially slower (attention cost grows faster than linearly).")
    print(f"long texts   : {len(long_texts)} texts, avg {long_words:.0f} words each: "
          f"{long_wall:.2f} s, {len(long_texts) / long_wall:.2f} texts/sec")
    print("peak memory  : " + (f"{mem:.0f} MB (peak working set)" if mem is not None
                               else "not available on this platform"))

    print("\n=== Correctness ===")
    results = []

    dims = {len(v) for v in vectors}
    results.append(report(dims == {EMBEDDING_DIM} and backend.dim == EMBEDDING_DIM,
                          f"dimension is exactly {EMBEDDING_DIM}", f"seen {sorted(dims)}"))

    worst = max(abs(l2_norm(v) - 1.0) for v in vectors)
    results.append(report(worst < 1e-3, "all vectors L2-normalized", f"max |norm-1| = {worst:.2e}"))

    a = backend.embed([texts[0]])[0]
    b = backend.embed([texts[0]])[0]
    sim = cosine(a, b)
    results.append(report(sim > 0.9999, "determinism (same text twice)", f"cosine = {sim:.6f}"))

    # Documents are embedded in batches but queries one at a time; padding in a batch could
    # shift values, so a text embedded inside a batch must match the same text alone.
    batch_vecs = backend.embed([texts[0], texts[1], CROSS_LINGUAL_PAIRS[0][0] * 3, texts[2]])
    bsim = cosine(batch_vecs[0], a)
    results.append(report(bsim > 0.9999, "batch vs single determinism (padding-safe)",
                          f"cosine = {bsim:.6f}"))

    # Cross-lingual: Nepali must sit closer to its English translation than to unrelated text.
    # Relative comparison only; absolute cosine values are model-specific.
    cl_ok = True
    for ne, en, other in CROSS_LINGUAL_PAIRS:
        v_ne, v_en, v_other = backend.embed([ne, en, other])
        related, unrelated = cosine(v_ne, v_en), cosine(v_ne, v_other)
        cl_ok &= related > unrelated
        print(f"    related={related:.3f} unrelated={unrelated:.3f}  {en[:50]}")
        print(margin_note(related, unrelated, "cross-lingual"))
    results.append(report(cl_ok, "cross-lingual: Nepali closer to its English translation"))

    # Romanized Nepali: the query must be closer to related Nepali than to unrelated Nepali.
    vecs = backend.embed([ROMAN_QUERY] + ROMAN_RELATED + ROMAN_UNRELATED + [ROMAN_HARD_NEGATIVE])
    q, rel, unrel, hard = vecs[0], vecs[1:3], vecs[3:5], vecs[5]
    rel_scores = [cosine(q, v) for v in rel]
    unrel_scores = [cosine(q, v) for v in unrel]
    print(f"    related={[round(s, 3) for s in rel_scores]} "
          f"unrelated={[round(s, 3) for s in unrel_scores]}")
    print(margin_note(min(rel_scores), max(unrel_scores), "Romanized vs unrelated"))
    # Every related text must beat every unrelated one (strict, so a weak result shows up).
    results.append(report(min(rel_scores) > max(unrel_scores),
                          f"Romanized Nepali {ROMAN_QUERY!r} closer to passport text"))

    hard_score = cosine(q, hard)
    print(f"    hard negative (citizenship) = {hard_score:.3f} vs passport text {rel_scores[0]:.3f}")
    print(margin_note(rel_scores[0], hard_score, "Romanized vs citizenship (hard negative)"))
    results.append(report(rel_scores[0] > hard_score,
                          "Romanized Nepali ranks passport text above citizenship text"))

    ok = all(results)
    print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
