# 019b – The language is part of the URL, and the API types are generated

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this finishes 019. It adds the Nepali/English toggle with a remembered choice, and TypeScript types generated from the API's own models. It does **not** build the Home page (019c). The page it ships is still the placeholder greeting.

## What we did
Every page now lives under `/ne/...` or `/en/...`. A visitor who arrives at `/` is sent to their saved choice, else their browser's language, else Nepali. A two-link toggle in the header switches language on the same page and remembers the choice. We also exported the API's response and request shapes from `api/models.py` into a schema file and generated `src/api/types.ts` from it, so the frontend cannot silently drift from the API.

## Why we did it
Pipeline position: ... -> website API (018) -> **language and types** -> Home (019c) -> ask box (021). The ask box needs the exact shape of `AskResponse`, and every screen needs to know which language it is in. A language in the URL keeps pages static and fast, lets a Nepali link and an English link be shared separately, and lets search engines index both.

## New concepts
- **Locale in the path.** `/ne/report` and `/en/report` are two real URLs. The alternative, deciding the language from a cookie while keeping one URL, would make each page dynamic and un-shareable by language.
- **Proxy (called middleware before Next.js 16).** Code that runs before a request reaches a page. Ours redirects `/` to a language. It must stay fast: no database, no slow calls.
- **`Accept-Language`.** A header the browser sends listing the visitor's preferred languages, such as `en-US,en;q=0.9,ne;q=0.8`. The `q` numbers are weights.
- **Prefetching.** Next.js quietly loads pages that a visible link points to, so a click feels instant. Those background requests go through the proxy like any other.
- **JSON Schema.** A standard description of the fields of a JSON document. Pydantic can produce one for each model; a generator turns it into TypeScript.
- **Generated code.** Code written by a tool from a source of truth. You never edit it; you change the source and regenerate.

## How it works
- `src/i18n/negotiate.ts`: `parseAcceptLanguage` ranks the header by weight and picks the first supported language; `pickLang` applies the order saved choice, browser, default.
- `src/i18n/paths.ts`: `stripLang` and `switchLangPath` turn `/ne/report` into `/en/report`, keeping the rest of the path.
- `src/proxy.ts`: a request with no language prefix is redirected; one with a prefix passes through. It only **reads** the saved choice.
- `src/i18n/cookie.ts` and `src/components/site/LanguageToggle.tsx`: clicking a language link saves it in a cookie, then navigates.
- `src/app/[lang]/layout.tsx`: validates the language (404 if unknown), sets `<html lang>`, and prepares both languages at build time.
- `frontend/scripts/export_api_schema.py`: reads `api/models.py` (needs only pydantic) and writes `frontend/api-schema.json`. `npm run gen:api` turns that into `src/api/types.ts`.
- `src/api/types.test.ts`: fails if the generated file is missing a model that the schema contains.

## Alternatives we didn't choose
- **Cookie-only language with one URL.** Simpler routing, but it makes pages dynamic and loses per-language URLs.
- **Saving the cookie inside the proxy.** This is what we built first, and it was wrong; see Problems.
- **A translation library.** Our needs are one flat dictionary with a compile-time check that every key exists in both languages. A library adds weight we do not need yet.
- **Importing the full FastAPI app to export its OpenAPI.** It needs the database driver and the model stack installed. Exporting just the Pydantic models needs one small package and covers every wire shape.

## Try it yourself
```powershell
cd frontend
npm test
npm run build
npm run start
# in a browser, open http://localhost:3000 : you land on /ne or /en
# press English, close the tab, open http://localhost:3000 again : you land on /en

# after api/models.py changes:
python frontend\scripts\export_api_schema.py
npm run gen:api
```
Expect the tests to pass, the build to list `/ne` and `/en` as pre-rendered, and the browser behaviour above.

## Problems we hit
- **A real bug, found only in a real browser.** The first version of the proxy saved the language cookie whenever a page with a language was requested. But the page for `/en` contains a link to `/ne`, which Next.js prefetches in the background, and that background request overwrote the cookie. So merely reading the English page quietly changed the saved choice to Nepali. All the unit tests passed. The fix: the proxy only reads the cookie; the language is saved only when a visitor clicks a language link. A regression test now pins it.
- **A script that ran itself.** A backtick in an npm script's text was treated by the shell as a command and re-ran the build. The script text now avoids backticks.
- **A shell command that killed its own shell.** `pkill -f next-server` matched the command that contained those words.

## What's next
019c: the real Home page: ridge and greeting, the photo box with the search pill inside it, the cycling placeholder, the bottom pill on scroll, "How Saral works" and "What Saral won't do".

## Check your understanding
1. Why does the proxy only read the language cookie instead of also writing it?
2. A visitor's browser sends `Accept-Language: fr-FR,en;q=0.4,ne;q=0.2`. Which language do they get at `/`, and why?
3. Someone adds a field to `AskResponse` in `api/models.py`. What must happen before the frontend can use it, and what test catches a missed step?

<details>
<summary>Answers</summary>

1. Pages prefetch the links they contain. The English page links to the Nepali page, so a background request to the Nepali URL would overwrite the saved choice if the proxy wrote it. Only a deliberate click should change the choice.
2. English. French is not supported, so it is skipped; English (0.4) outranks Nepali (0.2).
3. Re-run `python frontend\scripts\export_api_schema.py` and `npm run gen:api`, then commit both outputs. `types.test.ts` fails if the schema file contains a model that `types.ts` does not declare. It cannot notice if the schema file itself was not refreshed, so the export step is still on the person changing the models.
</details>
