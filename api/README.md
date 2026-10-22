# api

FastAPI app: JSON endpoints for search, ask, services, and offices.

Belongs here: routes, request/response models.
Does not belong here: HTML rendering, or retrieval logic (call into `rag/`).

When an endpoint or a model in `api/models.py` changes, the TypeScript types in `frontend/` must change in the same commit (CLAUDE.md).

Starlette's `ServerErrorMiddleware` re-raises after the unhandled-exception handler has sent its response, so a real uvicorn still logs a full traceback for anything that reaches it. Routes catch their own errors (class name only) so that should not happen; the known trigger, `SystemExit` from `db/migrate.py`, is now caught.
