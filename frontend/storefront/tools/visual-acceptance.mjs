import {chromium} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import {once} from "node:events";
import {execFileSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdir, readFile, readdir, writeFile} from "node:fs/promises";
import {join, resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {previewTemplates, startPreview} from "./preview.mjs";

const root = fileURLToPath(new URL("../../../", import.meta.url));
const stamp = new Date().toISOString().replaceAll(":", "-");
const output = resolve(root, "intake/workspace/f3", "visual-" + stamp);
const widths = [{width:1440,height:1000},{width:834,height:1112},{width:390,height:844}];
const appearances = ["light", "dark"];
const palettes = ["original", "wood", "fire", "earth", "metal", "water"];
const contexts = new Set(["product", "collection", "page.my-home"]);
const tags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];
const readingId = "cbebec38-7e2d-47bf-bcf9-6d7eff7e5f76";
const textSample = "Sample interpretation for the local design review.";
const vector = {wood:12,fire:14,earth:24,metal:35,water:15};
const notifications = {
  element_changes:{email:false,sms:false}, new_pieces:{email:false,sms:false}, promotions:{email:false,sms:false},
};
const apiFixtures = {
  "/me":{complete:true},
  "/profiles":{profiles:[{
    id:"pr_self",self:true,name:"Avery",reading_id:readingId,tiers:{metal:"yong"},current_until:null,
    chart:{pillars:["甲子","乙丑","丙寅","丁卯"]},lifetime:vector,recalc_remaining:3,
  }],groups:[],limit:10,recycle_bin:[]},
  ["/readings/" + readingId]:{
    reading_id:readingId,
    reading:{
      mode:"robust",no_recommendation:false,
      chart:{pillars:["甲子","乙丑","丙寅","丁卯"],pillar_alternatives:[["甲子"],["乙丑"],["丙寅"],["丁卯"]]},
      chart_composition:{center:vector},
      judgement:{tiers_display:{wood:"xi",fire:"ji",earth:"xian",metal:"yong",water:"uncertain"}},
      natal_demand:vector,current_demand:null,
    },
  },
  ["/readings/" + readingId + "/text"]:{text:textSample,status:"ready",next_after:1,generation:1,reset:false},
};
const revision = execFileSync("git", ["rev-parse", "HEAD"], {cwd:root, encoding:"utf8"}).trim();
const themeCss = await readFile(new URL("../theme/assets/orfate.css", import.meta.url));
const report = {
  baseRevision:revision,
  themeCssSha256:createHash("sha256").update(themeCss).digest("hex"),
  environment:"Local Liquid preview with synthetic fixtures. Transaction templates show their local initial or unavailable states.",
  widths,
  axe:{width:widths.at(-1).width,tags,scans:[]},
  checks:[],
  pages:[],
};
const photoCrops = new Map();

async function captureMotion(page, origin) {
  await page.goto(origin, {waitUntil:"load"});
  const slides = page.locator("[data-slide]");
  if (await slides.count() < 2) throw new Error("Expected the preview carousel to have two slides");
  const currentSlide = () => slides.evaluateAll(nodes => nodes.findIndex(node => !node.hidden));
  const before = await currentSlide();
  await page.clock.runFor(7000);
  report.checks.push({name:"reduced-motion-carousel",passed:before === await currentSlide(),milliseconds:7000});
}

async function comparePhoto(page, width, appearance, palette) {
  const photo = page.locator("[data-product-hero] img").first();
  if (await photo.count() === 0) {
    report.checks.push({name:"piece-photo-center",width,appearance,palette,status:"unverified",reason:"No preview photo"});
    return;
  }
  await photo.scrollIntoViewIfNeeded();
  const box = await photo.boundingBox();
  const size = 40;
  const crop = await page.screenshot({clip:{
    x:Math.round(box.x + (box.width - size) / 2),
    y:Math.round(box.y + (box.height - size) / 2),
    width:size,height:size,
  }});
  const key = width + "-" + palette;
  if (appearance === "light") photoCrops.set(key, crop);
  else report.checks.push({name:"piece-photo-center",width,palette,pixels:size ** 2,passed:crop.equals(photoCrops.get(key))});
  await page.evaluate(() => window.scrollTo(0, 0));
}

async function saveIndex() {
  const rows = report.pages.map(({name,route,shots}) => {
    const cells = widths.map(({width}) => {
      const links = shots.filter(s => s.width === width)
        .map(({file,appearance,palette}) => '<a href="' + file + '">' + appearance + ' ' + palette + '</a>');
      return "<td>" + links.join("<br>") + "</td>";
    });
    return "<tr><th scope=\"row\">" + name + "<br><small>" + route + "</small></th>" + cells.join("") + "</tr>";
  });
  const html = '<!doctype html><html lang="en"><meta charset="utf-8"><title>Orfate local visual acceptance</title>'
    + '<style>body{font:16px system-ui;margin:24px;color:#25231f}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:8px 12px;border:1px solid #c9c3b9;vertical-align:top}small{font-weight:normal}</style>'
    + '<h1>Orfate local visual acceptance</h1><p>' + report.environment + "</p>"
    + '<p>Base commit <code>' + revision.slice(0,12) + '</code> · <a href="report.json">Accessibility and screenshot report</a></p>'
    + "<table><thead><tr><th scope=\"col\">Template</th>" + widths.map(({width}) => '<th scope="col">' + width + " px</th>").join("")
    + "</tr></thead><tbody>" + rows.join("") + "</tbody></table></html>";
  await writeFile(join(output,"report.json"),JSON.stringify(report,null,2) + "\n");
  await writeFile(join(output,"index.html"),html);
}

async function capture(browser, origin, view) {
  const context = await browser.newContext({viewport:view,deviceScaleFactor:1,reducedMotion:"reduce",serviceWorkers:"block"});
  let preferences;
  try {
    await context.route("**/*", async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === "/apps/orfate/v1/preferences") return route.fulfill({json:preferences});
      const fixture = apiFixtures[url.pathname.replace(/^\/apps\/orfate\/v1/,"")];
      if (fixture) return route.fulfill({json:fixture});
      return route.continue();
    });
    const page = await context.newPage();
    for (const entry of report.pages) {
      for (const appearance of appearances) {
        await page.emulateMedia({colorScheme:appearance});
        for (const palette of entry.contextual ? palettes : ["original"]) {
          preferences = {appearance,palette:palette === "original" ? "original" : "element",view:"grid",grouped:true,notifications};
          const response = await page.goto(origin + entry.route, {waitUntil:"load"});
          const expectedStatus = entry.name === "404" ? 404 : 200;
          if (response?.status() !== expectedStatus) throw new Error("Unexpected preview status for " + entry.route);
          await page.locator("body[data-theme-ready]").waitFor();
          if (entry.name === "page.my-home") await page.getByRole("heading",{name:"Avery",exact:true}).waitFor();
          if (entry.name === "reading-result") await page.getByText(textSample,{exact:true}).waitFor();
          await page.evaluate(({appearance,palette}) => {
            const select = document.querySelector("[data-appearance]");
            select.value = appearance;
            select.dispatchEvent(new Event("change"));
            const toggle = document.querySelector("[data-original-colors]");
            toggle.checked = palette === "original";
            toggle.dispatchEvent(new Event("change"));
            if (palette !== "original") window.dispatchEvent(new CustomEvent("orfate:theme",{detail:palette}));
          }, {appearance,palette});
          const rendered = await page.evaluate(async () => {
            await document.fonts.ready;
            const images = [...document.images].filter(image => !image.closest("[hidden]"));
            for (const image of images) image.loading = "eager";
            await Promise.all(images.map(image => image.decode().catch(() => {})));
            const body = document.body;
            return {dark:body.classList.contains("dm"),palette:[...body.classList].find(name => name.startsWith("th-"))?.slice(3) ?? "original",
              scrollWidth:document.documentElement.scrollWidth};
          });
          if (rendered.dark !== (appearance === "dark") || rendered.palette !== palette) {
            throw new Error("Unexpected rendered palette for " + entry.name + " " + appearance + " " + palette);
          }

          const file = entry.name + "/" + view.width + "-" + appearance + "-" + palette + ".png";
          await page.screenshot({path:join(output,file),fullPage:true,animations:"disabled"});
          entry.shots.push({file,width:view.width,height:view.height,appearance,palette,scrollWidth:rendered.scrollWidth});

          if (entry.name === "product") await comparePhoto(page, view.width, appearance, palette);
          if (view === widths.at(-1)) {
            const result = await new AxeBuilder({page}).withTags(tags).analyze();
            report.axe.scans.push({name:entry.name,appearance,palette,violations:result.violations.map(
              ({id,impact,nodes}) => ({id,impact,targets:nodes.map(node => ({impact:node.impact,selector:node.target}))})
            )});
            const transitions = await page.evaluate(() => [...document.querySelectorAll("body, body *")].filter(
              node => [null,"::before","::after"].some(pseudo => getComputedStyle(node,pseudo).transitionDuration.split(",").some(
                duration => Number.parseFloat(duration) > 0
              ))
            ).length);
            report.checks.push({name:"reduced-motion-transitions",template:entry.name,appearance,palette,transitions,passed:transitions===0});
          }
        }
      }
    }
  } finally {
    await context.close();
  }
}

const represented = new Map(Object.entries(previewTemplates).map(([route,template]) => [template,route]));
represented.set("page", "/pages/preview");
represented.set("page.checkout", "/pages/checkout");
represented.set("page.my-home", "/pages/my-home");
represented.set("page.order-lookup", "/pages/order-lookup");
represented.set("page.orders", "/pages/orders");
represented.set("page.reading", "/pages/reading");
represented.set("search", "/search?q=stone");
represented.set("product", "/products/stone-study");
represented.set("404", "/visual-missing-page");
const templates = await readdir(new URL("../theme/templates/",import.meta.url));
const missing = templates.filter(file => file.endsWith(".json") && !represented.has(file.slice(0,-5)));
if (missing.length) throw new Error("Local preview routes required for " + missing.join(", "));
for (const [name,route] of represented) report.pages.push({name,route,contextual:contexts.has(name),shots:[]});
report.pages.push({name:"reading-result",route:"/pages/reading?reading=" + readingId,contextual:false,shots:[]});

delete process.env.ORFATE_PREVIEW_API_PORT;
delete process.env.ORFATE_PREVIEW_SIGNING_SECRET;
for (const flag of ["BAG","CHECKOUT","ORDERS","HOLDINGS","AFTERSALES","ELEMENT_EMAIL"]) {
  process.env["ORFATE_PREVIEW_" + flag + "_ENABLED"] = "true";
}
await mkdir(output, {recursive:true});
for (const {name} of report.pages) await mkdir(join(output,name));
const server = startPreview(0);
try {
  await once(server,"listening");
  const origin = "http://127.0.0.1:" + server.address().port;
  const browser = await chromium.launch({channel:"chrome"});
  try {
    const motionPage = await browser.newPage({reducedMotion:"reduce"});
    await motionPage.clock.install();
    await captureMotion(motionPage, origin);
    await motionPage.close();
    for (const view of widths) {
      await capture(browser, origin, view);
      console.log("Captured all previews at " + view.width + " px");
    }
    await saveIndex();
    console.log(output);
  } finally {
    await browser.close();
  }
} finally {
  await new Promise((resolveClose, reject) => server.close(error => error ? reject(error) : resolveClose()));
}
