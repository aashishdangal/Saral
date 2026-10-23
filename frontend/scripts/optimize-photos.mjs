// Makes the light WebP copies of the home-page photos that the site actually serves.
//
// The originals (2-4 MB JPEGs from Unsplash) live in <repo>/images/ and are gitignored. Only the
// small copies in frontend/public/photos/ are committed, because visitors are often on slow
// mobile data.
//
// Run from the frontend/ folder:
//   node scripts/optimize-photos.mjs
//
// Uses `sharp`. It is NOT in package.json: this relies on the copy Next.js installs as its own
// dependency, so do not add it separately.
//
// /images/ is gitignored, so on a fresh clone the originals must be re-downloaded from Unsplash
// into <repo>/images/ first (keep the file names listed below):
//   https://unsplash.com/photos/wTM4j6_9DR4  (Patan Durbar Square, Tobias Federle)
//   https://unsplash.com/photos/KKm1ua7MSf0  (Boudhanath Stupa, Raimond Klavins)
//   https://unsplash.com/photos/7cENZhgyf7c  (Phewa Lake, Meera Pankhania)
// Note that next/image re-encodes these files again at serve time (smaller sizes per device).
import { mkdirSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const here = path.dirname(fileURLToPath(import.meta.url));
const sourceDir = path.resolve(here, "../../images");
const outDir = path.resolve(here, "../public/photos");

const photos = [
  ["tobias-federle-wTM4j6_9DR4-unsplash.jpg", "patan.webp"],
  ["raimond-klavins-KKm1ua7MSf0-unsplash.jpg", "boudha.webp"],
  ["meera-pankhania-7cENZhgyf7c-unsplash.jpg", "phewa.webp"],
];

mkdirSync(outDir, { recursive: true });

for (const [from, to] of photos) {
  const target = path.join(outDir, to);
  await sharp(path.join(sourceDir, from))
    .rotate() // honour the camera's EXIF orientation, then drop the metadata
    .resize({ width: 2000, withoutEnlargement: true })
    .webp({ quality: 65 })
    .toFile(target);
  console.log(`${to}: ${Math.round(statSync(target).size / 1024)} KB`);
}
