import { copyFile, mkdir, readFile, readdir, rm } from "node:fs/promises";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const assets = new URL("theme/assets/", root);
const licenses = new URL("dist/licenses/", root);
await mkdir(licenses, {recursive: true});
for (const [family, variants] of [
  ["cormorant-garamond", ["normal", "italic"]],
  ["dm-sans", ["normal"]],
]) {
  const source = new URL(`node_modules/@fontsource-variable/${family}/`, root);
  for (const style of variants) {
    await copyFile(new URL(`files/${family}-latin-wght-${style}.woff2`, source),
      new URL(`${family}${style === "italic" ? "-italic" : ""}.woff2`, assets));
  }
  await copyFile(new URL("LICENSE", source), new URL(`${family}-OFL.txt`, licenses));
}

const entry = await readFile(new URL("orfate.js", assets), "utf8");
for (const name of await readdir(assets)) {
  if (/^page-.*\.js$/.test(name) && !entry.includes(name)) await rm(new URL(name, assets));
}
console.log(`Self-hosted fonts copied to ${fileURLToPath(assets)}`);
