# 020 – The service page template and the first (draft) service

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-22 · Committed straight to `main`

> **Scope, up front:** this builds the template and ONE service, `passport`, whose facts are all placeholders marked `TODO_VERIFY`. **No real fee, document or address is in the repo.** The page is a visibly marked draft until a person fills it from the official sources and sets a verification date. There is no services index page yet, and nothing on Home links here.

## What we did
We added `/ne/services/passport` and `/en/services/passport`. A service page shows what you need, the steps, the fees, where to go, and the sources as receipts, with a sidebar on wide screens. Content lives in `frontend/content/services/passport.json`, one hand-written file per service.

## Why we did it
Pipeline position: ... -> ask page (021) -> **service pages (020)** -> report form (022). The ask page answers any question; a service page is the hand-checked answer for the commonest ones, so it must never contain a guess.

## New concepts
- **Draft versus verified.** `verifiedOn` is `null` for a draft. A draft shows a notice instead of the "human-verified" badge and tells search engines not to index it.
- **`TODO_VERIFY` marker.** A gap in the content is written as this word. A test refuses to let a page be marked verified while the marker is anywhere in it, or while it has no sources.
- **Content as data.** The words are in a JSON file, not in a component. Adding a service means adding a file and one line in `src/content/services.ts`, not writing new UI.
- **`generateStaticParams` with Cache Components.** It lists the pages to build ahead of time (each language times each service). Slugs it does not list still reach the page, which calls `notFound()`.
- **Shared receipt.** The paper-slip look for a source is one component, `SourceReceipt`, used by both the ask page and the service page.

## How it works
- `src/content/services.ts` defines the `Service` type, loads the files, and offers `getService`, `serviceSlugs` and `isVerified`.
- `src/components/service/ServicePage.tsx` renders the page. Section headings, the badge and the notices come from the dictionary (`service` section, both languages).
- `src/app/[lang]/services/[slug]/page.tsx` builds the page and its metadata (canonical link, language alternates, `noindex` for drafts).
- Sources are `{ url, collected, ne, en }`. The host name shown on the receipt is taken from the URL, so it cannot disagree with the link.

## Alternatives we didn't choose
- **Real passport facts now.** We have none we have checked. Writing them from memory would break the project's one rule.
- **Markdown/YAML files at the repo root `content/`.** The README there suggests it, but importing outside `frontend/` is awkward; the data sits in `frontend/content/` as JSON instead. The root README should be updated when the first service is verified.
- **A database or CMS.** Hand-written files are reviewed in a commit, which is the verification trail.

## Try it yourself
```powershell
cd frontend
npm test
npm run build
npm run dev
```
Open `http://localhost:3000/en/services/passport`. Expect the "This is a draft" notice, `TODO_VERIFY` placeholders and "No sources have been added to this draft yet."

## Problems we hit
- **Unknown slugs return HTTP 200.** With Cache Components, a path that was not prebuilt streams its page first, so `notFound()` renders the not-found content and a `noindex` tag but the status code is already 200. This is how Next.js 16 documents it. Carried.
- **Guard checked by breaking it.** Making `isVerified` always true failed two tests (the draft notice and the verified-needs-no-gaps rule).

## What's next
022: the "report wrong information" form. Before the first real service goes live: fill `passport.json` from the sources, set `verifiedOn`, and add the sources.

## Check your understanding
1. Why does a draft carry `noindex`?
2. What stops a page with a missing fee from being marked verified?
3. Why is the host name on a receipt derived from the URL?

<details>
<summary>Answers</summary>

1. A search engine could show unchecked placeholders to citizens as if they were facts.
2. A test fails if `verifiedOn` is set while `TODO_VERIFY` appears anywhere in the file, or if there are no sources.
3. A typed-in host could say one site while the link goes to another.
</details>
