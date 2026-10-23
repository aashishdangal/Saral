# 022 – The "report wrong information" form

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-23 · Committed straight to `main`

> **Scope, up front:** this is the form only. The `POST /report` endpoint does **not** exist in `api/` yet (018c is unbuilt), so the request shape in `src/api/report.ts` is hand-written, and the form was only exercised against a stub server. Until the endpoint exists, a real submit fails with the "problem on our side" message.

## What we did
We built `/ne/report` and `/en/report`: five reason chips, a details box, an optional email, and a thank-you state. We added a report link in the footer, under every answer and "we don't know" message, on the ask page's error state, and on each service page. Those links carry what is being reported and where the visitor came from.

## Why we did it
Pipeline position: ... -> ask page (021) -> service page (020) -> **report form (022)** -> deploy (023). Saral promises answers only from official sources, so the way back for a citizen who finds a mistake has to exist before launch.

## New concepts
- **Radio inputs styled as chips.** Each chip is a real radio button with the visible pill drawn next to it. Keyboard arrows, screen readers and form behaviour come for free.
- **Validation message with focus.** If a reason is missing, the form says so in text and moves keyboard focus to the first reason, so the error is not only a colour change.
- **Open-redirect guard.** The "back" button goes to the `from` address in the link. `safeFromPath` only accepts paths on this site, so a crafted link cannot send a visitor to another site.
- **Double-submit guard.** While sending, the button is disabled and a second submit returns early, so a double click sends one report.
- **Keyed form.** The entry component gives the form a key made of the link's values, so a new link starts a fresh form.

## How it works
- `src/api/report.ts`: `submitReport()` returns `sent`, `rate-limited`, `unavailable`, `timeout` (20 s), `offline` or `error`, like `askQuestion`. It sends `{ reason, details, email?, page, lang }`.
- `src/components/report/ReportForm.tsx`: validates (a reason is required; "something else" also needs details), sends, and shows the result. What the visitor typed is kept when a send fails.
- `ReportEntry.tsx` reads `?about=` (what is reported, shown to the visitor) and `?from=` (a site path) from the address. `ReportLink.tsx` builds those links.
- The form never shows the server's own error text; all messages are in the dictionary.

## Alternatives we didn't choose
- **A preselected first reason** (as in the mockup). Defaulting to "wrong fee" would make careless submits look like fee reports.
- **Making details always required.** A person who only knows "this is out of date" should still be able to say so.
- **Promising what happens to the email.** The form states only what it sends (the message and the page address); the storage promise belongs to the endpoint, which is not decided yet.

## Try it yourself
```powershell
cd frontend
npm test
npm run dev
```
Open `http://localhost:3000/en/ask?q=passport`, press "Report wrong information" under an answer, press Send with nothing chosen (you get the message and focus), then choose a reason and send. Without a `/report` endpoint, expect the "problem on our side" message.

## Problems we hit
- **Low contrast on the error text in the dark theme.** axe flagged crimson text on the dark panel. Error text now uses the accent colour, which passes in both themes.
- **Self-kill while stopping test servers.** `pkill -f` with a name that also appeared in my own command line killed the shell (exit 144). I now keep process ids in files and kill by id.
- **Deliberate breakages caught:** skipping the reason check, removing the double-submit guard, loosening the redirect guard and skipping trimming each failed a test.

## What's next
018c: the real `POST /report` (storage, what may be stored, the privacy promise). Then replace the hand-written type with the generated one. After that: real services, then deploy.

## Check your understanding
1. Why does `safeFromPath` reject `//example.com`?
2. Why are the chips radio buttons and not plain buttons?
3. What does the form do with what the visitor typed if the send fails?

<details>
<summary>Answers</summary>

1. Browsers treat `//example.com` as a link to another site, so accepting it would let a crafted link send visitors elsewhere.
2. Radio buttons give a one-of-many choice, keyboard arrow movement and correct screen reader announcements without extra code.
3. It keeps it and shows a message, so the visitor can press Send again without retyping.
</details>
