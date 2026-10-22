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
```

## Where things live

| Path | What |
|---|---|
| `src/app/globals.css` | Design tokens for both themes, mapped into Tailwind (`bg-panel`, `text-ink`, `border-line`, ...) |
| `src/app/layout.tsx` | Self-hosted fonts, theme provider, the site shell |
| `src/i18n/dictionary.ts` | Every UI string in both languages. A missing translation is a compile error |
| `src/components/site/` | The shell, the logo mark, the theme toggle |

## Rules that bite

- Colours come from the tokens in `globals.css`. Never write a hex value in a component.
- Every user-visible string goes in the dictionary, in both languages. No exceptions.
- `api/models.py` is the source of truth for the wire format. When it changes, the TypeScript types change in the same commit (019b generates them).
- The mark in `Mark.tsx` is placeholder artwork until the real mascot exists.
- This is Next.js 16 with Cache Components on. Read `node_modules/next/dist/docs/` before relying on older habits.
