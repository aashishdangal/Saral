# 019c – The Home page: photo search, bottom pill, and the trust sections

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this finishes 019. It builds the Home page in both languages. It does **not** build the page the search sends you to (`/ask`, step 021), so submitting a question lands on a 404 until then. The three photos are colour stand-ins.

## What we did
We built Home as the approved mockups show it: a ridge line and greeting, a photo box with the search pill inside it, a lotus divider, a promise line, "How Saral works", "What Saral won't do" and a large wordmark. Changing the photo changes the example question shown in the search box. When the visitor scrolls past the real search box, a pill with the same text slides in at the bottom of the screen.

## Why we did it
Pipeline position: ... -> website API (018) -> frontend shell (019a) -> language and types (019b) -> **Home** -> ask flow (021). Home is the first page a citizen sees, so it states what Saral promises (answers only from official sources) before anyone asks anything.

## New concepts
- **`IntersectionObserver`.** A browser feature that tells you when an element enters or leaves the visible screen. We watch the real search box; when it leaves through the top, the bottom pill appears. Example: scroll down and the box is above the screen, so the pill shows.
- **`inert`.** An HTML attribute that makes an element unfocusable and invisible to screen readers. The hidden bottom pill uses it so keyboard users cannot Tab into something they cannot see.
- **`prefers-reduced-motion`.** A setting some people turn on because movement bothers them. When it is on, the placeholder does not cycle.
- **ARIA landmark.** A region such as `banner`, `main` or `complementary` that screen-reader users jump between. Text outside any landmark is easy to miss.
- **Accessible name.** What a screen reader says for a control. WCAG expects it to contain the visible text, so a voice user who says "click Saral AI" hits the right link.
- **Shared state in one client component.** `PhotoSearch` holds the slide, the example index and the typed text once, and both the main box and the bottom pill read it. Text typed in one appears in the other.
- **Compile-time dictionary shape.** The `Shape<typeof ne>` type means English must have the same keys, and the same kinds of values, as Nepali.

## How it works
- `src/i18n/dictionary.ts` gained a `home` section: photo captions and three questions per photo, the steps, the "won't do" list.
- `src/components/home/PhotoSearch.tsx` is the one client component. The placeholder rotates every 4 seconds unless reduced motion is on. Submit trims the text; empty focuses the box; otherwise it goes to `/{lang}/ask?q=...` with the text URL-encoded. The box allows 2000 characters, the API's limit.
- `HowItWorks.tsx` and `WontDo.tsx` are server components; step numbers go through `digits()` so Nepali pages show १, २, ३, ४.
- `Ridge.tsx`, `LotusDivider.tsx`, `Wordmark.tsx` are decoration and are hidden from screen readers.
- `SiteShell.tsx`: the notice strip is now an `<aside>` with a label, and the logo link has an explicit accessible name that contains "सरल AI".

## Alternatives we didn't choose
- **Listening to scroll events.** `IntersectionObserver` is cheaper and does not run on every pixel of scrolling.
- **Hiding the pill with `display:none` only.** An `inert` pill that animates in keeps the transition smooth while staying out of the Tab order when hidden.
- **Real photographs now.** We have none we are allowed to use; tokens keep the layout honest until we do.
- **Three example questions shown as chips.** The user asked for one question at a time in the box instead.

## Try it yourself
```powershell
cd frontend
npm run typecheck
npm test
npm run lint
npm run build
npm run dev
```
Expect `69 passed`, a clean build, and at `http://localhost:3000` the Nepali Home page. Click the dots under the photo: the placeholder changes. Scroll down: the pill appears near the bottom. Press Ask: you reach `/ne/ask?q=...`, which is a 404 until step 021.

## Problems we hit
- **Two real accessibility failures, found by an automated scan (axe-core).** The notice strip was outside any landmark, and the logo link's accessible name did not contain its visible words. Both are fixed and the scan now reports zero violations in six configurations.
- **Tests that could not fail.** The reduced-motion test passed without advancing time far enough to prove anything. It now advances 4000 ms. We found these by deliberately breaking the code and checking that a test noticed.

## What's next
021: the `/ask` page, calling `POST /ask`, with answered, "I don't know", loading, rate-limit, error and timeout states.

## Check your understanding
1. Why is the hidden bottom pill marked `inert`, not just invisible?
2. What would go wrong if `en` were missing a `home.steps` entry, and when would you find out?
3. Why does the page check `boundingClientRect.top < 0` before showing the pill?

<details>
<summary>Answers</summary>

1. Invisible elements can still receive keyboard focus. `inert` removes it from the Tab order and from screen readers until it is shown.
2. TypeScript would refuse to compile, and a test also compares list lengths, so you find out before the site is built.
3. The search box is also "not intersecting" when it is below the screen on first load. We only want the pill once the box has scrolled past the top, not when it has not been reached yet.
</details>
