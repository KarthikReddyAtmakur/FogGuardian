import { copyFileSync, mkdirSync, cpSync } from "node:fs";
const dir = "frontend/vendor/";
mkdirSync(dir, { recursive: true });
for (const [source, target] of Object.entries({
  "chart.js/dist/chart.umd.min.js": "chart.js",
  "leaflet/dist/leaflet.js": "leaflet.js",
  "leaflet/dist/leaflet.css": "leaflet.css",
  "lucide/dist/umd/lucide.min.js": "lucide.js",
  "@fontsource-variable/manrope/files/manrope-latin-wght-normal.woff2":
    "manrope.woff2",
  "lucide/LICENSE": "lucide.txt",
  "leaflet/LICENSE": "leaflet.txt",
  "chart.js/LICENSE.md": "chart.txt",
  "@fontsource-variable/manrope/LICENSE": "manrope.txt",
}))
  copyFileSync("node_modules/" + source, dir + target);
cpSync("node_modules/leaflet/dist/images", dir + "images", { recursive: true });
