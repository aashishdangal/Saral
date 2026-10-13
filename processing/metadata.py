"""Tag each record with the metadata step 004's `documents` / `chunks` schema requires (tag only).

Pure functions over strings and small dicts; no file access. Like dedup.py (010a) and routing.py
(008c) this DECIDES and never rewrites text: step 013 uploads rows from the result, and step 012
copies the same tags onto every chunk of a record.

Three decisions live here:
1. language: MEASURED from the text's script, never read from the crawler. The raw manifest's
   `language` is the language the site DECLARES (it says "ne" for 150 of 151 records, English PDFs
   included) and `discovered_language` is only the menu path a URL was found through. Retrieval
   filters on `language`, so using either would mislabel every English and mixed document. Do not
   "simplify" this back to a manifest lookup.
2. document_type: from title / URL patterns in site_rules.toml, NULL when nothing matches. NULL is
   the schema's "not yet classified" review queue; an unclear record is never guessed into "other".
3. crawl_date: the manifest's per-record `fetched_at`. A record without one is an error, never a
   made-up date, because crawl_date is shown in every citation.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from urllib.parse import urlparse

from processing.dedup import (
    OCR,
    REASON_OCR_MISSING,
    REASON_PREETI_MISSING,
    REASON_ROUTE_UNKNOWN,
)
from processing.site_rules import LANGUAGES, DocumentTypeRule, MetadataSettings

# `language_source` values: how a record's language was decided, so a reader can tell a
# measurement from a guess.
SOURCE_BODY, SOURCE_TITLE, SOURCE_SITE_DEFAULT = "body", "title", "site_default"
SOURCES = (SOURCE_BODY, SOURCE_TITLE, SOURCE_SITE_DEFAULT)

# A plan that holds any of these has documents whose repair never arrived (the same rule 012 uses).
PIPELINE_GAP_REASONS = {REASON_OCR_MISSING, REASON_PREETI_MISSING, REASON_ROUTE_UNKNOWN}


class MetadataError(ValueError):
    """The inputs break a precondition this step relies on; nothing should be trusted."""


# ------------------------------------------------------------------------- 1. language ----------


def count_scripts(text: str) -> tuple[int, int]:
    """(Devanagari characters, ASCII letters) in `text`.

    The Devanagari block (U+0900..U+097F) includes vowel signs, digits and the danda "।". They are
    counted because they are Nepali-script evidence too. On the real run, excluding the digits and
    the danda changes no verdict -- but vowel signs DO matter: counting base letters only flips one
    record (share 0.629) to `mixed`, so "the verdicts are the same either way" is true of digits and
    danda only, not of vowel signs. ASCII letters only on the Latin side: digits and punctuation
    ("2025", "(") say nothing about the language.
    """
    devanagari = sum("\u0900" <= ch <= "\u097f" for ch in text)
    latin = sum(ch.isascii() and ch.isalpha() for ch in text)
    return devanagari, latin


def devanagari_share(text: str | None, min_letters: int) -> float | None:
    """Devanagari / (Devanagari + ASCII letters), or None if there are too few letters to judge."""
    devanagari, latin = count_scripts(text or "")
    letters = devanagari + latin
    if letters < min_letters or letters == 0:
        return None
    return devanagari / letters


def language_from_share(share: float, ne_min_share: float, en_max_share: float) -> str:
    """ "ne" / "en" / "mixed". Both cut-offs are inclusive: exactly on a cut-off counts as ne / en."""
    if share >= ne_min_share:
        return "ne"
    if share <= en_max_share:
        return "en"
    return "mixed"


def language_from_text(
    text: str | None, min_letters: int, ne_min_share: float, en_max_share: float
) -> str | None:
    """ "ne" / "en" / "mixed" from the Devanagari share, or None if there is too little text to judge."""
    share = devanagari_share(text, min_letters)
    return None if share is None else language_from_share(share, ne_min_share, en_max_share)


def decide_language(
    body: str, title: str | None, settings: MetadataSettings
) -> tuple[str, str, float | None]:
    """(language, language_source, body_share). The first of these that can decide wins:

    1. the body has enough letters      -> measured on the body,   source "body"
    2. else the title has enough letters -> measured on the title,  source "title"
    3. else                              -> the site default,        source "site_default"
    The column is NOT NULL with no "unknown" value, so something must be written; the source field
    is what keeps a guess from passing as a measurement.

    `body_share` is the number the body verdict was made from, rounded to 3 places so a reviewer
    (and step 013) can see how close a label was to a cut-off. It is None whenever the body was too
    short to judge, even if the title then decided: the title's share is not recorded.
    """
    body_share = devanagari_share(body, settings.language_min_letters)
    if body_share is not None:
        language = language_from_share(
            body_share, settings.language_ne_min_share, settings.language_en_max_share
        )
        # The label is decided on the exact share; only the stored copy is rounded.
        return language, SOURCE_BODY, round(body_share, 3)
    from_title = language_from_text(
        title,
        settings.language_title_min_letters,
        settings.language_ne_min_share,
        settings.language_en_max_share,
    )
    if from_title is not None:
        return from_title, SOURCE_TITLE, None
    return settings.language_site_default, SOURCE_SITE_DEFAULT, None


# --------------------------------------------------------------------- 2. document_type ---------


def match_document_type(
    url: str, title: str | None, rules: tuple[DocumentTypeRule, ...]
) -> str | None:
    """The document_type of the first rule that matches, or None (= not yet classified)."""
    path = urlparse(url).path
    for rule in rules:
        if rule.title_regex is not None and not (title and rule.title_regex.search(title)):
            continue
        if rule.path_regex is not None and not rule.path_regex.search(path):
            continue
        return rule.document_type
    return None


# ----------------------------------------------------------------------- 3. crawl_date ----------


def check_crawl_date(value: str, url: str) -> str:
    """`value` unchanged if it is an ISO 8601 timestamp WITH a timezone, else MetadataError.

    documents.crawl_date is TIMESTAMPTZ; a bare local time would be read in the server's timezone.
    """
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise MetadataError(f"{url}: fetched_at {value!r} is not an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise MetadataError(f"{url}: fetched_at {value!r} has no timezone")
    return value


# ---------------------------------------------------------------------------- the tags ----------


def check_plan(plan: dict) -> None:
    """Refuse a plan with pipeline gaps: tagging records that were never repaired would be wrong."""
    reasons = set(plan["counts"]["reasons"]) | {e["reason"] for e in plan["records"].values()}
    gaps = sorted(reasons & PIPELINE_GAP_REASONS)
    if gaps:
        raise MetadataError(
            f"plan.json has records excluded as {', '.join(gaps)}: an upstream step (008c / 008d / "
            "009) did not finish. Fix that, re-run step 010a, then run this step."
        )


def tag_record(
    sha: str, entry: dict, text: str, crawl_date: str, settings: MetadataSettings
) -> dict:
    """The tags of one record, named after the `documents` columns they will fill."""
    title = entry["title_hint"] or None
    language, source, share = decide_language(text, title, settings)
    return {
        "content_hash": sha,
        "source_url": entry["url"],
        "title": title,
        "crawl_date": check_crawl_date(crawl_date, entry["url"]),
        "office_name_ne": settings.office_name_ne,
        "office_name_en": settings.office_name_en,
        "government_level": settings.government_level,
        "province": settings.province,
        "district": settings.district,
        "local_level": settings.local_level,
        "language": language,
        "language_source": source,
        "language_share": share,
        "document_type": match_document_type(entry["url"], title, settings.document_types),
        "is_ocr": entry["authoritative_text"] == OCR,
    }


def build_tags(
    plan: dict, texts: dict[str, str], crawl_dates: dict[str, str], settings: MetadataSettings
) -> dict:
    """Tags for every record the plan includes in chunking, keyed by body_sha256.

    `texts`: sha -> the authoritative text. `crawl_dates`: sha -> the manifest's fetched_at for the
    plan's URL. Both must hold every included record: a gap is an error, not a default.
    An excluded record gets no tags (nobody will upload it); it is listed with its reason.
    """
    check_plan(plan)
    records: dict[str, dict] = {}
    excluded: dict[str, dict] = {}
    for sha, entry in sorted(plan["records"].items()):
        if not entry["include_in_chunking"]:
            excluded[sha] = {"source_url": entry["url"], "reason": entry["reason"]}
            continue
        if sha not in crawl_dates:
            raise MetadataError(
                f"{entry['url']}: the manifest has no fetched_at date for this URL (no row, or a "
                "row whose fetched_at is empty), so no crawl_date. "
                "Every citation shows crawl_date, so one is never invented."
            )
        if sha not in texts:
            raise MetadataError(f"{entry['url']}: no authoritative text to measure the language on")
        records[sha] = tag_record(sha, entry, texts[sha], crawl_dates[sha], settings)

    types = Counter(r["document_type"] for r in records.values() if r["document_type"])
    counts = {
        "records": len(records),
        "excluded": len(excluded),
        # Every possible key is present (zero included) so the shape never depends on the data.
        "language": {
            lang: sum(r["language"] == lang for r in records.values()) for lang in LANGUAGES
        },
        "language_source": {
            src: sum(r["language_source"] == src for r in records.values()) for src in SOURCES
        },
        "document_type": dict(sorted(types.items())),
        "document_type_null": sum(r["document_type"] is None for r in records.values()),
    }
    return {
        "record_version": 1,
        "counts": counts,
        "settings": {
            "language_ne_min_share": settings.language_ne_min_share,
            "language_en_max_share": settings.language_en_max_share,
            "language_min_letters": settings.language_min_letters,
            "language_title_min_letters": settings.language_title_min_letters,
            "language_site_default": settings.language_site_default,
        },
        "excluded": excluded,
        "records": records,
    }
