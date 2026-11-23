import {readFile} from "node:fs/promises";
import {chromium} from "@playwright/test";

const normalize = value => value.trim().replaceAll(/['"]/g, "").replaceAll(/\s*,\s*/g, ",").toLowerCase();
function rgb(hex) {
  return "rgb(" + [1, 3, 5].map(index => parseInt(hex.slice(index, index+2), 16)).join(", ") + ")";
}

async function audit(path, channel) {
  const spec = JSON.parse(await readFile(new URL("../../../tools/preflight/design_baseline.json", import.meta.url), "utf8"));
  const css = await readFile(path, "utf8");
  const browser = await chromium.launch(channel ? {channel} : {});
  try {
    const page = await browser.newPage({reducedMotion:"reduce"});
    await page.route("**/*", route => route.abort());
    await page.setContent("<!doctype html><html lang='en'><body><button class='btn btn-inverse'>Button</button></body></html>");
    await page.addStyleTag({content:css});
    const problems = new Set();
    const palettes = ["original", ...Object.keys(spec.light_elements)];
    let comparisons = 0;
    for (const width of [1440, 834, 390]) {
      const viewport = {width,height:900};
      await page.setViewportSize(viewport);
      for (const mode of ["light","dark"]) {
        for (const palette of palettes) {
          const classes = [mode === "dark" && "dm", palette !== "original" && "th-"+palette].filter(Boolean).join(" ");
          const changes = mode === "dark" ? spec.dark_elements : spec.light_elements;
          const expected = {
            ...spec.base, ...(width <= 640 ? spec.mobile : {}),
            ...(mode === "dark" ? spec.dark : {}), ...(changes[palette] ?? {}),
          };
          const keys = Object.keys(expected);
          const actual = await page.evaluate(({classes, keys}) => {
            document.body.className = classes;
            const style = getComputedStyle(document.body);
            return keys.map(key => style.getPropertyValue(key));
          }, {classes, keys});
          for (const [index, key] of keys.entries()) {
            comparisons++;
            if (normalize(actual[index]) !== normalize(expected[key])) {
              problems.add(mode + "." + palette + "." + key + "." + width);
            }
          }
          if (palette !== "original" || mode !== "dark") continue;
          const button = page.getByRole("button");
          await page.mouse.move(viewport.width - 1, viewport.height - 1);
          for (const key of ["backgroundColor","color"]) {
            comparisons++;
            const value = await button.evaluate((element, property) => getComputedStyle(element)[property], key);
            if (value !== rgb(spec.dark_original_button[key])) problems.add("dark.original.button." + key);
          }
          await button.hover();
          comparisons++;
          const hover = await button.evaluate(element => getComputedStyle(element).backgroundColor);
          if (hover !== rgb(spec.dark_original_button.hoverBackgroundColor)) problems.add("dark.original.button.hoverBackgroundColor");
        }
      }
    }
    return {check:"design.variables", status:problems.size ? "fail" : "pass", issues:problems.size,
      combinations:36, comparisons, references:[...problems].sort().slice(0,20)};
  } finally {
    await browser.close();
  }
}

try {
  process.stdout.write(JSON.stringify(await audit(process.argv[2], process.argv[3])));
} catch {
  process.stdout.write(JSON.stringify({check:"design.variables",status:"unverified",reason:"theme_or_browser_unavailable"}));
  process.exitCode = 2;
}
