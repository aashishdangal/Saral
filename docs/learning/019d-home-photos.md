# 019d – Real photos on Home: small files, a scrim, and measured contrast

**Phase:** 1 · **Issue:** n/a · **PR:** n/a · **Date:** 2026-10-23 · Not yet committed

> **Scope, up front:** this replaces the three colour stand-ins from [019c](019c-home-page.md) with real photographs. It does **not** change the example questions (they stay about services, not about the place in the photo), add a phone-specific crop, or build `/ask` (step 021). We did not look at the result in a real browser this step (the Chrome extension was disconnected), so the checks below are automated measurements, not eyeballing.

## What we did
The home carousel now shows three of the developer's own Unsplash photos: Patan Durbar Square (Tobias Federle), Boudhanath Stupa (Raimond Klavins, shown first) and Phewa Lake (Meera Pankhania). The 2-4 MB originals stay on this PC in a gitignored `images/` folder. A script shrinks them to about 180-300 KB WebP files that we commit. The captions now name the place and credit the photographer.

## Why we did it
Pipeline position: ... -> frontend shell (019a) -> language and types (019b) -> Home (019c) -> **Home photos** -> ask flow (021). The page is for people on slow, paid mobile data in Nepal. A 4 MB photo can cost a visitor real money and several seconds before the page looks finished, so the work here is mostly about making the photos light, not about making them look nice.

## New concepts
- **Image weight.** The bytes a visitor must download. Three raw photos would be about 10 MB; ours are about 0.7 MB in total on disk, and a phone downloads only about 51-66 KB of each (see below).
- **WebP and quality.** WebP is an image format that is usually much smaller than JPEG at similar looks. "Quality 65" (scale 1-100) means we accept slightly softer detail to save bytes. Photos with soft sky and distant hills hide this well.
- **`srcset` and `sizes`.** `srcset` is a list of the same image at several widths. `sizes` tells the browser how wide the image will be on screen, e.g. "full width minus 48px on a phone". The browser combines these with the screen to pick the smallest file that still looks sharp. A phone 414px wide does not need a 2000px file.
- **`next/image`.** Next.js's `<Image>` component. It writes the `srcset` for us and serves resized versions through a built-in route, `/_next/image`. With `fill` it stretches to its parent box (like CSS `object-fit: cover`), so we do not have to give it a width and height.
- **LCP (Largest Contentful Paint).** The moment the biggest thing on screen finishes appearing; Google and users treat it as "the page has loaded". On Home that is the first photo.
- **`priority` vs lazy.** `priority` tells the browser to fetch the image immediately, before it would normally discover it. Lazy (the default) waits until the image is near the screen. Only the photo shown first gets `priority`; the other two are lazy, so they cost nothing until needed.
- **Scrim.** A see-through gradient laid over a photo so text on top stays readable. Ours fades the page colour in from the top, behind the search pill.
- **WCAG contrast ratio.** A number from 1:1 (invisible) to 21:1 (black on white). Normal text should reach 4.5:1; large text (about 24px, or 19px bold) needs 3:1.

## How it works
- `frontend/scripts/optimize-photos.mjs`: reads the originals from `images/`, uses `sharp` (already installed by Next) to rotate by the camera's orientation tag, resize to at most 2000px wide, and write WebP at quality 65 to `frontend/public/photos/` (`patan.webp` 178 KB, `boudha.webp` 307 KB, `phewa.webp` 193 KB). It is a script rather than a one-off command so anyone can reproduce the files.
- `frontend/src/components/home/PhotoSearch.tsx`: each slide keeps its `--photo-N` background colour and now holds an `<Image fill sizes=... alt="">`. The colour shows while the photo downloads, so a slow connection never shows a blank white box. `alt=""` is deliberate: the photo is decoration, and the caption below is the real text. `priority={i === START_PHOTO}` marks only the passport slot (Boudha) as eager. A new `div` with `bg-gradient-to-b` is the scrim, using `--panel`, so it lightens in the light theme and darkens in the dark theme and always matches the pill's text colour.
- `frontend/src/i18n/dictionary.ts`: captions in both languages now name the place and credit the photographer.
- `PhotoSearch.test.tsx`: two new tests check that slide N uses the right file with empty `alt`, and that only the first-shown image is not lazy.

## Alternatives we didn't choose
- **Commit the originals.** Simple, but 10 MB would live in git history forever, and we would likely serve them to phones.
- **Only a CSS `background-image`.** No automatic sizes, no lazy loading, no priority.
- **`unoptimized` on `<Image>`.** Serves our 2000px files as-is: no quota use, but phones download 178-307 KB each instead of 51-66 KB. This is our fallback if the Next optimiser's free Vercel quota ever runs out.
- **Keep the old placeholder questions tied to places.** We kept each slot's questions unrelated to its photo on purpose: the photo is atmosphere, the questions are the services.

## Try it yourself
```powershell
cd frontend
node scripts/optimize-photos.mjs   # needs the originals in ..\images\
npm test
npm run build
npm run dev
```
Expect three lines like `patan.webp: 178 KB`. To see what a phone gets, with `npm run dev` running, open `http://localhost:3000/_next/image?url=%2Fphotos%2Fphewa.webp&w=828&q=75` and look at the size in the browser's Network tab (we measured about 51-66 KB across the three).

## Problems we hit
- **Text over a photo was not readable.** We measured contrast per pixel with a throwaway script, not by eye. Without the scrim, typed text fell to about 2.7:1 (over the light Phewa photo in the light theme and the dark Boudha photo in the dark theme), and the grey placeholder text to about 2.0:1. With the scrim, typed text is at least 6.8:1 in the worst case, passing the 4.5:1 rule comfortably. The placeholder is at least 3.6:1 in the worst case, which passes the 3:1 large-text rule but not 4.5:1.

## Known limits (carried forward)
- Placeholder contrast is 3.6:1 in the light theme over Phewa. The reviewer judged this acceptable (it is large text, which needs 3:1). If it ever needs to be higher, raise the scrim from 85% to 90% in `PhotoSearch.tsx`.
- On a fresh clone the originals are missing (`images/` is gitignored): re-download them from Unsplash before running the script. The script's comments say this, and that `sharp` comes along with Next.js.
- No phone-specific crop. `object-cover` cuts the sides of the photo at about 680px tall, so a subject at the edge could be cropped out.
- The Next optimiser counts against Vercel's free image-optimisation quota.
- Not looked at in a real browser this step.
- Photo credit is not required by the Unsplash licence; we give it because it is honest.

## Teaching point
`next/image` with `fill` and `sizes` lets the browser pick the smallest file that fits the screen, so a phone gets an image a few hundred pixels wide instead of 2000. Put `priority` on only the one image seen first: on all three it would preload all three and throw away the saving on slow mobile data. A flat-colour background behind the image is a cheap placeholder that avoids a blank box while it loads.

A related habit from this step: measure contrast over a photo instead of guessing. Brightest and darkest patches sit under different words, and the light and dark themes change the worst case.

## What's next
017-1: the evaluation question set (real questions with expected answers and sources), so that retrieval and answer quality can be measured before we build more on top.

## Check your understanding
1. Why does a phone download only 51-66 KB of a photo whose file on disk is 178-307 KB?
2. Why is only one of the three images given `priority`?
3. Why measure the contrast per pixel in both themes instead of checking one screenshot?

<details>
<summary>Answers</summary>

1. `next/image` writes a `srcset` and `sizes`, and the browser asks `/_next/image` for a version near the phone's width (828 here), which Next resizes and recompresses.
2. `priority` makes the browser fetch it immediately, which helps LCP for the photo shown first. Doing it for all three would make the page download two photos nobody sees yet.
3. The worst case differs by photo and theme (light Phewa in light theme, dark Boudha in dark theme). One screenshot would hide the other cases, and our eyes are poor judges of 2.7:1 vs 4.5:1.
</details>
