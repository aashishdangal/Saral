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
    return SiteRules(
        domain=domain,
        chrome_dom_chars=data["chrome_dom_chars"],
        chrome_payload_chars=data["chrome_payload_chars"],
        content_dom_margin=data["content_dom_margin"],
        content_payload_margin=data["content_payload_margin"],
        context_allowance=allowance,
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
