# frontend

The citizen-facing site: Next.js (App Router), TypeScript, Tailwind v4. Nepali first, English second, light and dark themes.

Belongs here: pages, components, design tokens, the dictionary of UI strings, tests.
Does not belong here: retrieval or answer logic (the API in `api/` owns that), invented government facts.

```powershell
cd frontend
npm install
npm run dev        # http://localhost:3000
npm run typecheck
npm test
npm run lint
npm run build
npm run gen:api    # regenerate src/api/types.ts from api-schema.json
```

## Where things live

| Path | What |
|---|---|
| `src/app/globals.css` | Design tokens for both themes, mapped into Tailwind (`bg-panel`, `text-ink`, `border-line`, ...) |
| `src/app/[lang]/layout.tsx` | Self-hosted fonts, theme provider, the site shell |
| `src/i18n/dictionary.ts` | Every UI string in both languages. A missing translation is a compile error |
| `src/proxy.ts`, `src/i18n/negotiate.ts` | `/` redirects to the visitor's language. The proxy only reads the saved choice |
| `src/app/[lang]/` | Every page lives under `/ne` or `/en` |
| `src/api/types.ts` | Generated API types. Do not edit by hand |
| `src/components/site/` | The shell, the logo mark, the theme toggle |
| `src/components/ask/`, `src/api/client.ts` | The ask page and the `POST /ask` client. Set `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) |

## Rules that bite

- Colours come from the tokens in `globals.css`. Never write a hex value in a component.
- Every user-visible string goes in the dictionary, in both languages. No exceptions.
- `api/models.py` is the source of truth for the wire format. When it changes, run `python frontend/scripts/export_api_schema.py` then `npm run gen:api` and commit both results in the same commit as the endpoint.
- The proxy never writes the language cookie. Only a click on a language link does (a background prefetch of the other language must not change the saved choice).
- The mark in `Mark.tsx` is placeholder artwork until the real mascot exists.
- This is Next.js 16 with Cache Components on. Read `node_modules/next/dist/docs/` before relying on older habits.
