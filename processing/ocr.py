"""OCR one PDF with Tesseract (nep+eng), page by page, with per-page confidence. Step 009.

Why OCR at all: step 008b proved that a damaged Devanagari text layer cannot be repaired from the
text (the glyph that was lost is gone), and 008c routed such documents, plus scans whose text layer
is Latin gibberish, to `ocr`. Reading the rendered page image gets the real letters back (measured
on the charter: `नागररक` 5 -> 0 and `नागरिक` 0 -> 5).

THREE FLOORS every consumer of this module's output must know:

1. TABLES ARE NOT RECOVERED. Tesseract returns a table's cells as flowing prose; the column
   structure (which fee belongs to which service) is lost. Measured on the charter's fee table.
   OCR'd text must never be treated as a parsed fee table. Records say `tables_recovered: false`.
2. OCR IS BEST EFFORT. It makes real errors and inserts noise (the spike saw `Fa राहदानी` and
   `क. €evt/Verification`). A high `mean_confidence` is NOT a correctness guarantee: Tesseract can
   be confidently wrong, and the number is Tesseract's own opinion of itself.
3. OCR TEXT REPLACES THE DAMAGED TEXT LAYER. For a body_sha256 that has an OCR record, the chunker
   must use that record and not the 007b text layer; otherwise the repaired document stays
   quarantined (routed to `ocr`) forever.

Memory: a document may have 36 pages and a 300-DPI page image is megabytes, so pages are rendered,
recognised and released one at a time, never held together.

Config (environment or .env, same unprefixed style as the other keys): TESSDATA_PREFIX (default
models/tessdata in the repo) and OCR_DPI (default 300, the value the feasibility spike validated).
"""

from __future__ import annotations

import io
import os
import re
import statistics
import subprocess
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium
from dotenv import load_dotenv

TEXT_SOURCE = "ocr"
LANGUAGES = "nep+eng"
PAGE_SEGMENTATION_MODE = 3  # --psm 3: fully automatic layout, what the spike validated
DEFAULT_DPI = 300
# Threads per Tesseract process. ONE by default: this pipeline parallelises by running an
# instance per site, so a Tesseract that helps itself to every core turns N instances into N
# processes each fighting for the same 16 threads. Measured: four instances held a Ryzen 7 7700
# at 87% and overheated it. With this at 1, cores used == instances running.
DEFAULT_OMP_THREAD_LIMIT = 1
# Words Tesseract itself scores below this are "low confidence". 60 is the project's chosen
# line, recorded in every record so the number's meaning travels with the data.
LOW_CONFIDENCE_BELOW = 60
# A single page that takes longer than this is treated as a failure rather than hanging the run.
PAGE_TIMEOUT_SECONDS = 300
_MAX_ERROR_CHARS = 300

# Tesseract's TSV has 12 columns; the last (text) may itself contain anything but a tab.
_TSV_COLUMNS = 12
_WORD_LEVEL = "5"

# U+200C ZERO WIDTH NON-JOINER and U+200D ZERO WIDTH JOINER.
_ZERO_WIDTH = re.compile("[\u200c\u200d]")


class OcrError(RuntimeError):
    """Tesseract or the renderer failed (or is not installed). Carries a readable reason."""


# --------------------------------------------------------------------------- configuration -----


def tessdata_dir() -> Path:
    """The folder holding nep/eng/osd .traineddata (models/ is gitignored, so it is configurable).

    The key is TESSDATA_PREFIX, the name Tesseract itself reads and the one .env.example already
    declares. Empty or unset means the project's own models/tessdata: the system Tesseract install
    only ships eng+osd, so the project's folder must be the default. A relative value is resolved
    against the repo root, as rag/embeddings.py does for HF_HOME.
    """
    load_dotenv()  # so a value in .env works, not just one exported in the shell
    repo_root = Path(__file__).resolve().parent.parent
    configured = os.getenv("TESSDATA_PREFIX", "").strip()
    if not configured:
        return repo_root / "models" / "tessdata"
    path = Path(configured)
    return path if path.is_absolute() else repo_root / path


def ocr_dpi() -> int:
    load_dotenv()
    # `or`: an empty value (as in .env.example) means "use the default", like tessdata_dir().
    raw = os.getenv("OCR_DPI", "").strip() or str(DEFAULT_DPI)
    try:
        dpi = int(raw)
    except ValueError:
        raise OcrError(f"OCR_DPI must be an integer, got {raw!r}") from None
    if not 72 <= dpi <= 1200:  # below 72 is unreadable; above 1200 is pure memory waste
        raise OcrError(f"OCR_DPI must be between 72 and 1200, got {dpi}")
    return dpi


def omp_thread_limit() -> int:
    """Threads one Tesseract process may use. See DEFAULT_OMP_THREAD_LIMIT for why it is 1."""
    load_dotenv()
    raw = os.getenv("OCR_THREADS", "").strip() or str(DEFAULT_OMP_THREAD_LIMIT)
    try:
        threads = int(raw)
    except ValueError:
        raise OcrError(f"OCR_THREADS must be an integer, got {raw!r}") from None
    if threads < 1:
        raise OcrError(f"OCR_THREADS must be at least 1, got {threads}")
    return threads


# --------------------------------------------------------------------------- text cleanup -------


def strip_zero_width(text: str) -> str:
    """Remove ZWNJ and ZWJ. A deliberate, lossy choice, made on an ASSUMPTION we have not verified.

    The assumption: these characters change how a conjunct is DRAWN (half-form vs explicit
    halant), not WHICH word it is, so removing them is safe for meaning. In return, text that
    differs only by them compares equal, which keyword search, dedup hashes and the 008b lexicon
    matching all need. Tesseract also uses them inconsistently (it emitted `अतिरिक्ताङ्` + ZWNJ at
    a line end), so they are as often OCR noise as typography.

    THE SAME STRIP MUST BE APPLIED EVERYWHERE ELSE, or exact and keyword matching will disagree:
    to user queries (a Nepali Unicode keyboard can produce ZWJ/ZWNJ) and to the other extractors.
    Today extract_html.normalize_text does NFC only and keeps them, so HTML text and OCR text can
    differ on a joiner. That alignment is future work (query handling / dedup), not done here.
    The cost of stripping: a conjunct may render in its other form. Display only.
    """
    return _ZERO_WIDTH.sub("", text)


def normalise_text(text: str) -> str:
    """Windows line endings -> \\n, zero-width joiners removed, NFC (CLAUDE.md).

    Order matters: strip the joiners BEFORE NFC, because removing one can put a base and a
    combining mark next to each other, and NFC should then see them as the pair they are.
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", strip_zero_width(text))
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


# --------------------------------------------------------------------------- Tesseract ----------


def run_tesseract(png: bytes, dpi: int, psm: int | None = None) -> str:
    """The ONE place that starts the Tesseract binary (tests monkeypatch this). Returns TSV text.

    TSV rather than plain text because it carries a confidence per word. The TSV mode is switched
    on with `-c tessedit_create_tsv=1` instead of the `tsv` config name: that name lives in a
    `configs/` folder which our tessdata_best download does not have.

    `psm` is the Tesseract page segmentation mode. None (the default, and what page OCR passes)
    means PAGE_SEGMENTATION_MODE, so step 009's command is unchanged. Table cells pass 6 (one block
    of text) because a lone cell has no page layout to discover (step 009b).
    """
    mode = PAGE_SEGMENTATION_MODE if psm is None else psm
    command = [
        "tesseract", "stdin", "stdout",
        "-l", LANGUAGES,
        "--psm", str(mode),
        "--dpi", str(dpi),
        "-c", "tessedit_create_tsv=1",
    ]  # fmt: skip
    # Hand the RESOLVED folder to the child explicitly (the configured value may be empty or
    # relative); we never write to os.environ ourselves.
    # OMP_THREAD_LIMIT caps OpenMP inside Tesseract. Without it one page spreads across every
    # core, so running one instance per site oversubscribes the machine many times over.
    env = {
        **os.environ,
        "TESSDATA_PREFIX": str(tessdata_dir()),
        "OMP_THREAD_LIMIT": str(omp_thread_limit()),
    }
    try:
        done = subprocess.run(
            command,
            check=False,
            input=png,
            capture_output=True,
            env=env,
            timeout=PAGE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:  # not installed / not on PATH / hung
        raise OcrError(f"could not run tesseract: {type(exc).__name__}: {exc}") from exc
    if done.returncode != 0:
        stderr = done.stderr.decode("utf-8", errors="replace").strip()
        raise OcrError(f"tesseract exited with {done.returncode}: {stderr[:_MAX_ERROR_CHARS]}")
    return done.stdout.decode("utf-8")


def check_toolchain() -> str:
    """Fail BEFORE the run starts if OCR cannot work; return the engine version for provenance.

    Without this, a missing binary would be recorded as a failure on every page of every
    document and the run would look like a long series of unlucky pages.
    """
    try:
        done = subprocess.run(
            ["tesseract", "--version"], check=False, capture_output=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OcrError(
            f"tesseract is not usable ({type(exc).__name__}); install it and put it on PATH"
        ) from exc
    # Older builds print the version on stderr, newer on stdout; the first line is the version.
    banner = (done.stdout or done.stderr).decode("utf-8", errors="replace")
    version = banner.splitlines()[0].strip() if banner.strip() else ""
    if not version:
        raise OcrError("tesseract --version printed nothing")
    for language in LANGUAGES.split("+"):
        if not (tessdata_dir() / f"{language}.traineddata").is_file():
            raise OcrError(
                f"{language}.traineddata not found in {tessdata_dir()}; "
                "set TESSDATA_PREFIX to the folder that has nep and eng"
            )
    return version


def parse_tsv(tsv: str) -> list[dict]:
    """The words of one page: [{"line": (block, paragraph, line), "text": str, "conf": float}].

    Only level-5 rows are words (levels 1-4 are page/block/paragraph/line boxes, which carry
    conf -1 and no text). A level-5 row with no text left after cleanup, or with a negative
    confidence, is not a word either, so it counts toward nothing.
    """
    words = []
    saw_header = False
    # Windows Tesseract writes `\r\r\n` in the TSV, so drop every \r before splitting on \n.
    for row in tsv.replace("\r", "").split("\n"):
        if not row:
            continue
        if row.startswith("level\t"):
            saw_header = True
            continue
        fields = row.split("\t", _TSV_COLUMNS - 1)
        if len(fields) != _TSV_COLUMNS:  # a truncated row would silently shorten the page
            raise OcrError(f"malformed TSV row: {row[:80]!r}")
        if fields[0] != _WORD_LEVEL:
            continue
        text = strip_zero_width(fields[11]).strip()
        try:
            conf = float(fields[10])
        except ValueError:
            raise OcrError(f"malformed TSV confidence: {fields[10]!r}") from None
        if text and conf >= 0:
            words.append({"line": (fields[2], fields[3], fields[4]), "text": text, "conf": conf})
    if not saw_header:
        # Empty stdout (or anything that is not TSV) would otherwise read as "a page with no words"
        # and silently replace a text-heavy page's text layer with nothing.
        raise OcrError(f"tesseract output has no TSV header: {tsv[:80]!r}")
    return words


def words_to_text(words: list[dict]) -> str:
    """Rebuild reading text: words joined by a space, lines by \\n, paragraphs by a blank line."""
    parts: list[str] = []
    previous = None
    for word in words:
        line = word["line"]
        if previous is not None:
            if line[:2] != previous[:2]:  # (block, paragraph) changed: blank line
                parts.append("\n\n")
            elif line != previous:  # same paragraph, next line
                parts.append("\n")
            else:  # same line
                parts.append(" ")
        parts.append(word["text"])
        previous = line
    return normalise_text("".join(parts))


# --------------------------------------------------------------------------- page records -------


def page_record(page_number: int, tsv: str) -> dict:
    """Turn one page's TSV into a page record (text + how much to trust it)."""
    words = parse_tsv(tsv)
    text = words_to_text(words)
    confidences = [w["conf"] for w in words]
    low = sum(1 for c in confidences if c < LOW_CONFIDENCE_BELOW)
    return {
        "page": page_number,
        "status": "ok",
        "error": None,
        "text_source": TEXT_SOURCE,  # on every page too: a chunker may only ever see one page
        "text": text,
        "char_count": len(text),
        "word_count": len(words),
        # None, not 0, for a page with no words: "no measurement" must not read as "0% trusted".
        "mean_confidence": round(statistics.fmean(confidences), 2) if words else None,
        "low_confidence_share": round(low / len(words), 4) if words else None,
        "low_confidence_words": low,
    }


def failed_page_record(page_number: int, exc: BaseException) -> dict:
    """A page that could not be OCR'd. Empty text, never invented text."""
    message = f"{type(exc).__name__}: {exc}"[:_MAX_ERROR_CHARS]
    return {
        "page": page_number,
        "status": "failed",
        "error": message,
        "text_source": TEXT_SOURCE,
        "text": "",
        "char_count": 0,
        "word_count": 0,
        "mean_confidence": None,
        "low_confidence_share": None,
        "low_confidence_words": 0,
    }


def render_page(pdf: pdfium.PdfDocument, index: int, dpi: int) -> bytes:
    """Render page `index` (0-based) to PNG bytes, releasing the page image before returning."""
    page = pdf[index]
    try:
        # PDF user space is 72 units per inch, so scale = dpi / 72 gives the requested DPI.
        image = page.render(scale=dpi / 72).to_pil()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", dpi=(dpi, dpi))
        return buffer.getvalue()
    finally:
        page.close()


def ocr_pdf(path: Path, dpi: int, on_page=None) -> list[dict]:
    """OCR every page of a PDF; a page that fails is recorded as failed and the run goes on.

    `on_page(record)` is called after each page (the CLI uses it for progress). Only `Exception`
    is caught, so Ctrl-C still stops the run.
    """
    pdf = pdfium.PdfDocument(str(path))  # read-only: pdfium never writes to the source file
    records = []
    try:
        if len(pdf) == 0:
            # Backstop: today pdfium refuses to open a 0-page file, but 0 pages OCR'd of 0 pages
            # would otherwise count as a complete, empty document.
            raise OcrError(f"{path.name} has no pages")
        for index in range(len(pdf)):
            try:
                record = page_record(index + 1, run_tesseract(render_page(pdf, index, dpi), dpi))
            except Exception as exc:  # noqa: BLE001 - any failure must be recorded, not fatal
                record = failed_page_record(index + 1, exc)
            records.append(record)
            if on_page:
                on_page(record)
    finally:
        pdf.close()
    return records


# --------------------------------------------------------------------------- document record -----

RECORD_VERSION = 1


def build_record(
    *, body_sha256: str, url: str, title_hint, kind: str, reasons: list[str],
    pages: list[dict], engine: str, dpi: int, extra: dict | None = None,
) -> dict:  # fmt: skip
    """The "repaired text record" for one document; the format steps 008d and the chunker read.

    Aggregates are weighted by words, so a long page counts for more than a near-empty one.
    """
    ok = [p for p in pages if p["status"] == "ok"]
    words = sum(p["word_count"] for p in ok)
    scored = [p for p in ok if p["word_count"]]
    mean = sum(p["mean_confidence"] * p["word_count"] for p in scored) / words if words else None
    low = sum(p["low_confidence_words"] for p in ok)
    record = {
        "record_version": RECORD_VERSION,
        "body_sha256": body_sha256,
        "url": url,
        "title_hint": title_hint,
        "kind": kind,
        # CLAUDE.md: OCR'd text must be flagged as such. Top-level, not buried in `ocr` below.
        "text_source": TEXT_SOURCE,
        # Prefer this record over the 007b text layer for this body_sha256 when chunking.
        "supersedes_text_layer": True,
        # OCR returns table cells as flowing prose. Nothing here is a parsed table, and a fee read
        # from this text must be checked against the source document before anyone relies on it.
        "tables_recovered": False,
        # Machine-readable WHY, so a reader of the data (not just of this comment) knows fees in
        # this text are prose and not a parsed table.
        "tables_recovered_reason": "ocr_flattens_tables",
        "routed_because": reasons,
        "ocr": {
            "engine": engine,
            "languages": LANGUAGES,
            "dpi": dpi,
            "page_segmentation_mode": PAGE_SEGMENTATION_MODE,
            "low_confidence_below": LOW_CONFIDENCE_BELOW,
        },
        # False if any page failed: the text is then missing pages and must not be used as final.
        "complete": bool(pages) and len(ok) == len(pages),
        "page_count": len(pages),
        "failed_pages": [p["page"] for p in pages if p["status"] == "failed"],
        # Pages that OCR'd without error but produced no words. Blank pages are legitimate, so these
        # are flagged for a human, not failed; a text-heavy page in this list is a red flag.
        "empty_pages": [p["page"] for p in ok if p["word_count"] == 0],
        "char_count": sum(p["char_count"] for p in ok),
        "word_count": words,
        "mean_confidence": round(mean, 2) if mean is not None else None,
        "low_confidence_share": round(low / words, 4) if words else None,
        "pages": pages,
    }
    # `extra` carries what only some work lists add (017d-1: the reviewed-verdict provenance and the
    # per-document gate summary). Step 009's own call passes nothing, so its records are unchanged.
    if extra:
        record.update(extra)
    return record


def record_is_current(
    record: object, *, body_sha256: str, page_count: int, engine: str, dpi: int
) -> bool:
    """Can an existing record stand in for a fresh OCR run? (the resume test)

    Complete AND produced by the same settings: a different DPI or engine version gives different
    text, and silently keeping the old text would make the provenance fields a lie.
    """
    if not isinstance(record, dict) or record.get("record_version") != RECORD_VERSION:
        return False
    settings = record.get("ocr") or {}
    return (
        record.get("body_sha256") == body_sha256
        and record.get("complete") is True
        and record.get("page_count") == page_count
        and settings.get("engine") == engine
        and settings.get("dpi") == dpi
        and settings.get("languages") == LANGUAGES
        and settings.get("low_confidence_below") == LOW_CONFIDENCE_BELOW
    )
