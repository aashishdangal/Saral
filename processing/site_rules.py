"""Load per-site filtering rules from site_rules.toml into plain dataclasses.

Kept apart from filtering.py so that filtering stays free of file I/O: tests build SiteRules
objects directly (or via `site_rules_from_dict`) without touching the disk.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "site_rules.toml"
# A plausible share of content-tested pages that end up as has_content. Outside this band the
# chrome/margin numbers are not discriminating, which is nearly always a config mistake -- but
# not always, so a site may override it. See SiteRules.content_share_bounds.
DEFAULT_CONTENT_SHARE_BOUNDS = (0.05, 0.95)
LABELS = ("keep_service", "keep_context", "skip")
REQUIRED_KEYS = (
    "chrome_dom_chars",
    "chrome_payload_chars",
    "content_dom_margin",
    "content_payload_margin",
)


class SiteConfigError(ValueError):
    """The rules for a site are missing or invalid; the message says what to add."""


@dataclass(frozen=True)
class Rule:
    label: str
    reason: str
    path_regex: re.Pattern | None = None
    title_regex: re.Pattern | None = None
    except_title_regex: re.Pattern | None = None


@dataclass(frozen=True)
class SiteRules:
    domain: str
    chrome_dom_chars: int
    chrome_payload_chars: int
    content_dom_margin: int
    content_payload_margin: int
    context_allowance: float = 0.10  # developer's global rule, so a default is intended
    # The share of content-tested pages that may come out as has_content. The default suits a
    # site whose pages vary; a site whose CMS puts the same thin content on every page declares
    # its own (see customs.gov.np and the note in site_rules.toml).
    content_share_bounds: tuple[float, float] = DEFAULT_CONTENT_SHARE_BOUNDS
    rules: tuple[Rule, ...] = field(default_factory=tuple)


def _rx(value: str | None) -> re.Pattern | None:
    return re.compile(value, re.IGNORECASE) if value else None


def site_rules_from_dict(domain: str, data: dict) -> SiteRules:
    rules = []
    for raw in data.get("rules", []):
        # A typo'd label would silently produce an unknown class downstream, so fail loudly.
        if raw["label"] not in LABELS:
            raise SiteConfigError(f"{domain}: unknown label {raw['label']!r}")
        if not (raw.get("path_regex") or raw.get("title_regex")):
            raise SiteConfigError(f"{domain}: rule {raw['reason']!r} has no path_regex or title_regex")
        rules.append(
            Rule(
                label=raw["label"],
                reason=raw["reason"],
                path_regex=_rx(raw.get("path_regex")),
                title_regex=_rx(raw.get("title_regex")),
                except_title_regex=_rx(raw.get("except_title_regex")),
            )
        )
    # No silent defaults for calibration: inheriting another site's numbers would misclassify
    # pages without any visible error.
    for key in REQUIRED_KEYS:
        if key not in data:
            raise SiteConfigError(
                f"Site {domain!r} is missing required key {key!r}. Add it under "
                f'[sites."{domain}"] in site_rules.toml (measure it on a real crawl run; '
                "do not copy another site's value)."
            )
    allowance = data.get("context_allowance", 0.10)
    if not 0 <= allowance < 1:
        # 1.0 would divide by zero in the budget formula; >1 or <0 is meaningless.
        raise SiteConfigError(f"Site {domain!r}: context_allowance must be in [0, 1), got {allowance!r}")
    bounds = tuple(data.get("content_share_bounds", DEFAULT_CONTENT_SHARE_BOUNDS))
    if len(bounds) != 2 or not all(isinstance(b, (int, float)) for b in bounds):
        raise SiteConfigError(
            f"Site {domain!r}: content_share_bounds must be two numbers, got {bounds!r}"
        )
    low, high = float(bounds[0]), float(bounds[1])
    if not 0 <= low <= high <= 1:
        raise SiteConfigError(
            f"Site {domain!r}: content_share_bounds must satisfy 0 <= low <= high <= 1, "
            f"got ({low}, {high})"
        )
    return SiteRules(
        domain=domain,
        chrome_dom_chars=data["chrome_dom_chars"],
        chrome_payload_chars=data["chrome_payload_chars"],
        content_dom_margin=data["content_dom_margin"],
        content_payload_margin=data["content_payload_margin"],
        context_allowance=allowance,
        content_share_bounds=(low, high),
        rules=tuple(rules),
    )


def load_site_rules(domain: str, path: Path = DEFAULT_RULES_PATH) -> SiteRules:
    with path.open("rb") as handle:  # tomllib wants bytes and always reads UTF-8
        sites = tomllib.load(handle).get("sites", {})
    if domain not in sites:
        # No silent default: without a measured chrome baseline every page would look like
        # content, so an unconfigured site must be an error, not a guess.
        raise SiteConfigError(
            f'No filtering rules for {domain!r} in {path}. Add a [sites."{domain}"] block '
            "with chrome_dom_chars, chrome_payload_chars, content_dom_margin and "
            "content_payload_margin measured on a real crawl."
        )
    return site_rules_from_dict(domain, sites[domain])


# ----------------------------------------------------------------- extraction settings --------

EXTRACTION_KEYS = (
    "chrome_df_share",
    "shared_df_share",
    "df_gap_margin",
    "expected_chrome_blocks",
    "chrome_blocks_tolerance",
    "shared_flag",
    "chrome_min_pages",
    "payload_min_chars",
    "short_text_chars",
    "short_text_flag",
    "document_flag",
)


@dataclass(frozen=True)
class ExtractionSettings:
    """Settings for processing/extract_html.py, from the [sites."<domain>".extraction] table."""

    chrome_df_share: float  # a text block on >= this share of the run's pages is chrome
    # Blocks between shared_df_share and chrome_df_share are KEPT but marked: repeated content
    # (e.g. a FAQ list embedded in every FAQ page) that step 010 (dedup) must handle.
    shared_df_share: float
    # The run fails if any block's document frequency is within this distance of chrome_df_share.
    df_gap_margin: float
    # Complementary guard: the run fails if the number of chrome blocks differs from this by
    # more than chrome_blocks_tolerance (a fraction), e.g. because the site changed its layout.
    expected_chrome_blocks: int
    chrome_blocks_tolerance: float
    shared_flag: str
    chrome_min_pages: int  # below this many pages, document frequency means nothing: refuse
    payload_min_chars: int  # shorter payload strings are never text
    short_text_chars: int  # a page with fewer surviving characters gets short_text_flag
    short_text_flag: str
    document_flag: str  # page whose text lives in an embedded document (legitimately empty)


def load_extraction_settings(domain: str, path: Path = DEFAULT_RULES_PATH) -> ExtractionSettings:
    with path.open("rb") as handle:
        site = tomllib.load(handle).get("sites", {}).get(domain)
    data = (site or {}).get("extraction")
    if data is None:
        raise SiteConfigError(f'No [sites."{domain}".extraction] table in {path}.')
    missing = [key for key in EXTRACTION_KEYS if key not in data]
    if missing:
        raise SiteConfigError(f"Site {domain!r} extraction settings are missing: {', '.join(missing)}")
    if not 0 < data["chrome_df_share"] <= 1:
        raise SiteConfigError(f"Site {domain!r}: chrome_df_share must be in (0, 1]")
    if not 0 < data["shared_df_share"] < data["chrome_df_share"]:
        raise SiteConfigError(f"Site {domain!r}: need 0 < shared_df_share < chrome_df_share")
    if data["df_gap_margin"] < 0:
        raise SiteConfigError(f"Site {domain!r}: df_gap_margin must be >= 0")
    return ExtractionSettings(**{key: data[key] for key in EXTRACTION_KEYS})


# ---------------------------------------------------------------- document settings ------------

DOCUMENT_KEYS = (
    "suspect_latin_share",
    "suspect_min_letters",
    "suspect_no_to_unicode_char_share",
)


@dataclass(frozen=True)
class DocumentSettings:
    """Settings for processing/extract_docs.py, from the [sites."<domain>".documents] table."""

    # title_hint is Devanagari but at least this share of the text's letters is Latin -> suspect.
    suspect_latin_share: float
    # Texts with fewer Devanagari+Latin letters than this are too short for either signal.
    suspect_min_letters: int
    # At least this share of the characters in non-standard fonts sit in fonts with no
    # /ToUnicode map -> suspect.
    suspect_no_to_unicode_char_share: float


def load_document_settings(domain: str, path: Path = DEFAULT_RULES_PATH) -> DocumentSettings:
    with path.open("rb") as handle:
        site = tomllib.load(handle).get("sites", {}).get(domain)
    data = (site or {}).get("documents")
    if data is None:
        raise SiteConfigError(f'No [sites."{domain}".documents] table in {path}.')
    missing = [key for key in DOCUMENT_KEYS if key not in data]
    if missing:
        raise SiteConfigError(f"Site {domain!r} documents settings are missing: {', '.join(missing)}")
    for key in ("suspect_latin_share", "suspect_no_to_unicode_char_share"):
        if not 0 < data[key] <= 1:
            raise SiteConfigError(f"Site {domain!r}: {key} must be in (0, 1]")
    if data["suspect_min_letters"] < 0:
        raise SiteConfigError(f"Site {domain!r}: suspect_min_letters must be >= 0")
    return DocumentSettings(**{key: data[key] for key in DOCUMENT_KEYS})


# ------------------------------------------------------------------- dedup settings ------------

DEDUP_KEYS = (
    "near_duplicate_jaccard",
    "shingle_words",
    "min_shingles",
    "expected_shared_blocks",
    "expected_shared_chars",
)


@dataclass(frozen=True)
class DedupSettings:
    """Settings for processing/dedup.py, from the [sites."<domain>".dedup] table."""

    near_duplicate_jaccard: float  # a pair at or above this similarity is REPORTED (never merged)
    shingle_words: int  # words per shingle when comparing texts
    # A record with fewer shingles than this is too short to compare (a title or a date line).
    min_shingles: int
    # GUARD: the shared-block set 007a wrote must be the one this plan was calibrated on.
    expected_shared_blocks: int
    expected_shared_chars: int


def load_dedup_settings(domain: str, path: Path = DEFAULT_RULES_PATH) -> DedupSettings:
    with path.open("rb") as handle:
        site = tomllib.load(handle).get("sites", {}).get(domain)
    data = (site or {}).get("dedup")
    if data is None:
        raise SiteConfigError(f'No [sites."{domain}".dedup] table in {path}.')
    missing = [key for key in DEDUP_KEYS if key not in data]
    if missing:
        raise SiteConfigError(f"Site {domain!r} dedup settings are missing: {', '.join(missing)}")
    if not 0 < data["near_duplicate_jaccard"] <= 1:
        raise SiteConfigError(f"Site {domain!r}: near_duplicate_jaccard must be in (0, 1]")
    if data["shingle_words"] < 1:
        raise SiteConfigError(f"Site {domain!r}: shingle_words must be >= 1")
    if data["min_shingles"] < 1:
        raise SiteConfigError(f"Site {domain!r}: min_shingles must be >= 1")
    for key in ("expected_shared_blocks", "expected_shared_chars"):
        if data[key] < 0:
            raise SiteConfigError(f"Site {domain!r}: {key} must be >= 0")
    return DedupSettings(**{key: data[key] for key in DEDUP_KEYS})


def tables_cross_check(domain: str, path: Path = DEFAULT_RULES_PATH) -> bool:
    """Should step 009b cross-check this site's fee tables? Default True.

    A site opts out with `cross_check = false` under [sites."<domain>".tables]. The cost is
    measured in TABLES, not pages: opmcm has 2,900 and customs 2,860, roughly five hours each,
    while every cell produced is `verified: false` and unusable until a human checks it against
    the PDF. Opting out is recorded in the output, never silent -- see processing/tables_run.py.
    """
    with path.open("rb") as handle:
        site = tomllib.load(handle).get("sites", {}).get(domain)
    data = (site or {}).get("tables")
    if data is None:
        return True  # no table settings at all means the default: do the cross-check
    value = data.get("cross_check", True)
    if not isinstance(value, bool):
        raise SiteConfigError(
            f"Site {domain!r}: tables.cross_check must be true or false, got {value!r}"
        )
    return value


# ----------------------------------------------------------------- metadata settings ------------

METADATA_KEYS = (
    "office_name_ne",
    "office_name_en",
    "government_level",
    "language_ne_min_share",
    "language_en_max_share",
    "language_min_letters",
    "language_title_min_letters",
    "language_site_default",
)
GOVERNMENT_LEVELS = ("federal", "provincial", "district", "local")
# The values the documents.language CHECK constraint allows (db/migrations/001_initial_schema.sql).
LANGUAGES = ("ne", "en", "mixed")


@dataclass(frozen=True)
class DocumentTypeRule:
    """One title/path pattern -> document_type. Both patterns must match when both are given."""

    document_type: str
    title_regex: re.Pattern | None = None
    path_regex: re.Pattern | None = None


@dataclass(frozen=True)
class MetadataSettings:
    """Settings for processing/metadata.py, from the [sites."<domain>".metadata] table."""

    office_name_ne: str
    office_name_en: str
    government_level: str
    # Place columns: all None for a federal site. A provincial site must name its province.
    province: str | None
    district: str | None
    local_level: str | None
    # Devanagari share of (Devanagari + ASCII letters): >= ne_min is "ne", <= en_max is "en".
    language_ne_min_share: float
    language_en_max_share: float
    language_min_letters: int  # a body with fewer letters is too short to judge
    language_title_min_letters: int  # the same bar, for a title (titles are short by nature)
    language_site_default: str  # the last resort when neither body nor title can be judged
    document_types: tuple[DocumentTypeRule, ...] = field(default_factory=tuple)


def load_metadata_settings(domain: str, path: Path = DEFAULT_RULES_PATH) -> MetadataSettings:
    with path.open("rb") as handle:
        site = tomllib.load(handle).get("sites", {}).get(domain)
    data = (site or {}).get("metadata")
    if data is None:
        raise SiteConfigError(f'No [sites."{domain}".metadata] table in {path}.')
    missing = [key for key in METADATA_KEYS if key not in data]
    if missing:
        raise SiteConfigError(
            f"Site {domain!r} metadata settings are missing: {', '.join(missing)}"
        )
    for key in ("office_name_ne", "office_name_en"):
        # documents.office_name is NOT NULL and non-empty: an empty name fails at upload time.
        if not str(data[key]).strip():
            raise SiteConfigError(f"Site {domain!r}: {key} must not be empty")
    if data["government_level"] not in GOVERNMENT_LEVELS:
        raise SiteConfigError(
            f"Site {domain!r}: government_level must be one of {GOVERNMENT_LEVELS}"
        )
    place = {key: data.get(key) for key in ("province", "district", "local_level")}
    if data["government_level"] == "provincial" and not place["province"]:
        raise SiteConfigError(f"Site {domain!r}: a provincial site must set province")
    if data["government_level"] == "federal" and any(place.values()):
        raise SiteConfigError(f"Site {domain!r}: a federal site belongs to no province or district")
    if not 0 <= data["language_en_max_share"] < data["language_ne_min_share"] <= 1:
        raise SiteConfigError(
            f"Site {domain!r}: need 0 <= language_en_max_share < language_ne_min_share <= 1"
        )
    for key in ("language_min_letters", "language_title_min_letters"):
        if data[key] < 1:
            raise SiteConfigError(f"Site {domain!r}: {key} must be >= 1")
    if data["language_site_default"] not in LANGUAGES:
        raise SiteConfigError(f"Site {domain!r}: language_site_default must be one of {LANGUAGES}")
    rules = []
    for raw in data.get("document_types", []):
        if not raw.get("document_type"):
            raise SiteConfigError(f"Site {domain!r}: a document_types rule has no document_type")
        if not (raw.get("title_regex") or raw.get("path_regex")):
            raise SiteConfigError(
                f"Site {domain!r}: document_types rule {raw['document_type']!r} has no "
                "title_regex or path_regex"
            )
        try:
            rules.append(
                DocumentTypeRule(
                    document_type=raw["document_type"],
                    title_regex=_rx(raw.get("title_regex")),
                    path_regex=_rx(raw.get("path_regex")),
                )
            )
        except re.error as exc:
            raise SiteConfigError(
                f"Site {domain!r}: bad regex in document_types rule {raw['document_type']!r}: {exc}"
            ) from exc
    return MetadataSettings(
        office_name_ne=data["office_name_ne"],
        office_name_en=data["office_name_en"],
        government_level=data["government_level"],
        province=place["province"],
        district=place["district"],
        local_level=place["local_level"],
        language_ne_min_share=data["language_ne_min_share"],
        language_en_max_share=data["language_en_max_share"],
        language_min_letters=data["language_min_letters"],
        language_title_min_letters=data["language_title_min_letters"],
        language_site_default=data["language_site_default"],
        document_types=tuple(rules),
    )
