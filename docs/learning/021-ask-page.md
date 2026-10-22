# 021 – The ask page: asking the API and showing every way it can end

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this is the front end of `POST /ask`. It does **not** include the "report wrong information" link or form (022), and it has not been run against the real API: it was exercised against a stub server that returns each kind of reply.

## What we did
We built `/ne/ask` and `/en/ask`. The question is read from the address (`?q=...`), sent to the API, and the page shows one of: an answer with numbered sources, a "we don't know" message with help links, a rate-limit notice, a "service unavailable" notice, a timeout notice, an "offline" notice, or a generic error. A search box stays pinned at the bottom for the next question.

## Why we did it
Pipeline position: ... -> website API (018) -> Home (019c) -> **ask page** -> service pages (020). This is where the project's main promise becomes visible: every claim is followed by the source it came from and the date we collected it.

## New concepts
- **Outcome type.** `askQuestion()` never throws. It returns one value, such as `{ kind: "rate-limited", retryAfterSeconds }`, so the page uses a `switch` and TypeScript warns if a case is missing.
- **`AbortSignal.timeout` and `AbortSignal.any`.** The first cancels a request after a set time (we use 60 seconds, because a sleeping free-tier server can take most of a minute). The second combines our timer with "the visitor left the page".
- **Keyed state.** The result is stored together with the question and attempt it answers. If the question changes, the old answer simply does not match the key, so it can never appear under the wrong question.
- **`useSearchParams` and `Suspense`.** The question is only known in the browser, so the reader sits inside a `Suspense` boundary and the rest of the page is still prerendered.
- **`aria-live="polite"`.** A region whose changes a screen reader announces: "Searching the sources…" and then the result.
- **Citation anchors.** Each claim carries links like `#source-2` to the receipt it cites, so a click scrolls to and highlights the matching source.

## How it works
- `src/api/client.ts` posts the question. 200 with `status: "answered"` or `"abstained"` is checked for the expected fields (anything else is an error), 429 yields the retry delay and help links, 503 means unavailable, a network failure means offline, our own timer means timeout.
- `src/components/ask/useAsk.ts` runs the request, cancels it on change or leaving, and turns on a "the service is waking up" message after 6 seconds.
- `Answer.tsx` renders claims and receipts (office, page title, collection date, a link to the source). On wide screens the receipts sit in a sticky right column.
- `Notice.tsx` and `HelpLinks.tsx` render every non-answer in the same calm card.
- `src/components/search/SearchForm.tsx` is the pill search box, moved out of `PhotoSearch` so Home and the ask page share it.
- Error messages come from our dictionary, in the page's language. The server's own `detail` text is never shown, except the fixed "we don't know" message the API sends for an abstention.
- Numbers (citation numbers, dates, the retry delay) use Nepali numerals on the Nepali page. Dates are shown as the API's `YYYY-MM-DD`; converting to the Nepali (Bikram Sambat) calendar is carried to later.

## Alternatives we didn't choose
- **A server component calling the API.** The question is personal and the API is a separate service that may be asleep; showing a loading state needs the browser.
- **Streaming the answer.** The API returns the finished answer in one reply.
- **Auto-retry on 429/503.** It would hide the problem and add load; the visitor presses "Try again".
- **Showing the server's error text.** It is English-only and not written for citizens.

## Try it yourself
```powershell
cd api
uvicorn api.main:app --port 8000
# second terminal
cd frontend
npm run dev
```
Open `http://localhost:3000/ne`, ask a question, and you should reach `/ne/ask?q=...` with a loading line, then an answer with sources. Set `NEXT_PUBLIC_API_URL` if the API is not on port 8000. Stop the API and ask again to see the offline notice.

## Problems we hit
- **A small miss found by looking at the screenshot.** The retry delay on the Nepali page showed "60" instead of "६०". A test now pins it.
- **A test that cannot fail.** Deliberately breaking the code showed the "ignore a late reply" check changes nothing, because the keyed state already prevents the wrong answer from appearing. We left the check in, as it also avoids updating state after the page is gone, and did not claim a test for it.

## What's next
020: the service page template. 022: the "report wrong information" form.

## Check your understanding
1. Why does `askQuestion` return a value for a 503 instead of throwing?
2. How does the page avoid showing question A's answer under question B?
3. Why do we show our own error text instead of the API's `detail`?

<details>
<summary>Answers</summary>

1. Every ending is expected and must be shown to the citizen. A returned `kind` makes the page handle each one in a `switch`, and the compiler flags a missing case.
2. The result is stored with a key made of the question and attempt number. The page only shows a result whose key matches the current question and attempt.
3. Our text is in the page's language and written for citizens, and we never risk showing technical details.
</details>
