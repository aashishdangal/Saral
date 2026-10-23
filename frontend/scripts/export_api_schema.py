"""Export the API's wire models as one JSON Schema file: frontend/api-schema.json.

api/models.py is the single definition of the JSON the API sends and receives. This script turns
it into a snapshot the frontend generates its TypeScript types from (`npm run gen:api`). It needs
only pydantic, not the database or the model stack, so it runs anywhere:

    python frontend/scripts/export_api_schema.py

Run it, then `npm run gen:api`, and commit both results whenever api/models.py changes.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from api import models  # noqa: E402  (needs ROOT on sys.path first)

# Every wire model, in the order they should appear in the generated types.
NAMES = [
    "HealthResponse",
    "ErrorResponse",
    "SearchHit",
    "SearchResponse",
    "AskRequest",
    "Source",
    "Claim",
    "AskResponse",
    "AskUnavailable",
    "ReportRequest",
    "ReportResponse",
    "ReportRateLimited",
]


def main() -> None:
    defs: dict[str, dict] = {}
    for name in NAMES:
        schema = getattr(models, name).model_json_schema(ref_template="#/$defs/{model}")
        defs.update(schema.pop("$defs", {}))
        defs[name] = schema
    document = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "SaralApi",
        "description": "Generated from api/models.py by frontend/scripts/export_api_schema.py. Do not edit.",
        "type": "object",
        "additionalProperties": False,
        "properties": {name: {"$ref": f"#/$defs/{name}"} for name in NAMES},
        "required": NAMES,
        "$defs": defs,
    }
    out = ROOT / "frontend" / "api-schema.json"
    out.write_text(json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} with {len(defs)} definitions")


if __name__ == "__main__":
    main()
