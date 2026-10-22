# 019a – The frontend scaffold: tokens, themes, fonts, and the site shell

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this is the first of three sub-steps of 019. It builds the empty house: the project, the colours, the fonts, the frame every page sits in. It does **not** build the language toggle (019b), the generated API types (019b) or the Home page (019c). The page it ships is a placeholder greeting.

## What we did
We created `frontend/` with Next.js 16, TypeScript and Tailwind v4. We put the approved design's colours into one place (`src/app/globals.css`) as tokens for a light and a dark theme, self-hosted the two fonts, and built the shell: a strip saying Saral is not a government website, a rounded panel with a woven-pattern band, a header with the danphe logo mark and a theme toggle, and a footer disclaimer. Every UI string lives in `src/i18n/dictionary.ts` in both languages from day one.

## Why we did it
Pipeline position: ... -> answer -> website API (018) -> **frontend shell** -> Home (019c) -> ask box (021). Everything after this assumes the colours, fonts, theme switch and dictionary already exist. Building them first means no later step has to retrofit "and make it work in dark mode" or "and translate it".

## New concepts
- **Design token.** A named value for a design decision, such as `--primary`, instead of a hex colour scattered through the code. Change the token once and every use follows.
- **CSS custom property.** A variable in CSS (`--ink: #0f1b2d`) read back with `var(--ink)`. Switching theme just swaps the values of the same names.
- **`color-mix()`.** A CSS function that blends two colours. We use it to get "ink at 64%" for secondary text. The text hierarchy is one ink colour at different opacities, not a separate grey palette.
- **Tailwind `@theme inline`.** Tells Tailwind to generate utilities such as `bg-panel` and `text-ink` that read our variables. Example: `className="bg-panel text-ink"` gets the right colours in both themes with no `dark:` prefix.
- **`data-theme` attribute.** `next-themes` sets `data-theme="dark"` on `<html>`. Our CSS reads it. One attribute decides the whole theme.
- **Hydration mismatch.** React warns when the HTML the server sent differs from what the browser builds first. A theme that is only known in the browser causes this. We avoid it by always rendering both toggle icons and letting CSS show one.
- **Server vs client component.** Most of the shell renders on the server. `ThemeToggle` starts with `"use client"` because it reacts to clicks. Keeping the client part small keeps the page light.
- **Unicode range subsets.** Fontsource splits a font into per-script files (Devanagari, Latin). The browser downloads only the files whose characters a page actually uses.
- **Skip link.** The first Tab stop is a hidden link, "Skip to main content", that appears on focus. Keyboard users jump past the header.

## How it works
- `src/app/globals.css`: the two token sets (`:root` and `[data-theme="dark"]`), the opacity-derived `--muted`, `--line`, `--wash`, the Tailwind mapping, the `.dhaka-band` pattern, a focus ring, and a reduced-motion rule.
- `src/app/layout.tsx`: imports the font CSS, wraps the app in `ThemeProvider` (default is the visitor's system setting) and renders `SiteShell`.
- `src/components/site/SiteShell.tsx`: strip, panel, band, header, `<main id="main">`, footer. A server component.
- `src/components/site/Mark.tsx`: the danphe as inline SVG. Its fills are `var(--primary)` and `var(--mark)`, so it recolours with the theme.
- `src/components/site/ThemeToggle.tsx`: reads `resolvedTheme`, flips it on click.
- `src/i18n/dictionary.ts`: `ne` is declared first, `en` is typed as "every key `ne` has". Leaving a key out of `en` is a TypeScript error.

## Alternatives we didn't choose
- **`next/font/google`.** It downloads fonts from Google at build time, which needs network access during the build. Fontsource ships the files in `node_modules`.
- **`next/font/local` for each file.** It cannot attach a unicode range, so a Devanagari file and a Latin file for the same weight would fight over the same family name.
- **A `.dark` class instead of `data-theme`.** Either works. The attribute reads more clearly in CSS and is what `next-themes` expects here.
- **Initialising shadcn/ui now.** Nothing in the shell needs a shadcn component yet. We add it when the first component does.
- **A toggle that waits for the browser (`mounted` state).** That makes the first paint show the wrong icon. Rendering both and letting CSS choose has no flash.

## Try it yourself
```powershell
cd frontend
npm install
npm run typecheck
npm test
npm run build
npm run dev
```
Expect `tsc` to print nothing, `8 passed`, a build listing `/` as static, and a page at `http://localhost:3000` with the greeting. Press the round button at the top right: the whole page changes theme and stays that way after a reload.

## Problems we hit
- **A dependency conflict.** The scaffold pinned `@types/node@20`; Vitest needs 22 or newer. We moved the types to 22 to match the Node we run, rather than forcing the install.
- **A type error from `as const`.** It turned every Nepali string into a literal type, so the English set could not match. Declaring `en` against the keys of `ne` fixed it, and turned "missing translation" into a compile error.
- **A weak test, found by deliberately breaking the code.** Our check "the logo has no hard-coded hex colour" passed even after we put one in, because jsdom rewrites `#f2a33a` into `rgb(242, 163, 58)`. The test now looks for both forms.
- **A lint rule.** Next.js wants `<Link>` for the home link, not a plain `<a>`.

## What's next
019b: the Nepali/English toggle with a remembered choice, and TypeScript types generated from the API schema so they cannot drift from `api/models.py`.

## Check your understanding
1. Why does `ThemeToggle` render both the sun and moon icons instead of choosing one in JavaScript?
2. What happens at compile time if someone adds a string to `ne` but forgets `en`, and why is that better than a test alone?
3. Why did the "no hex colours" test pass when it should have failed, and how did we find out?

<details>
<summary>Answers</summary>

1. The server does not know the visitor's theme, so choosing in JavaScript would make the first render differ from the browser's, causing a hydration mismatch or a flash of the wrong icon. With both rendered, CSS shows the right one from the `data-theme` attribute, which `next-themes` sets before the page paints.
2. `en` is typed as every key of `ne`, so TypeScript refuses to compile. A compile error stops the build before anything ships, whereas a test only helps if someone runs it.
3. jsdom normalises colours: a hex value written into a style comes back as `rgb(...)`, so a hex-only search found nothing. We found it by temporarily writing a hard-coded colour into the component to see whether any test noticed. None did, so we widened the test.
</details>
