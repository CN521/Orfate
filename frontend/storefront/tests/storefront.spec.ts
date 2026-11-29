import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("mobile navigation and predictive search work with keyboard and focus", async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("/");
  const menu = page.getByRole("button", {name:"Open menu"});
  await menu.click();
  await expect(page.getByRole("dialog", {name:"Menu"})).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeFocused();
  await page.getByRole("button", {name:"Open search"}).click();
  const drawer = page.getByRole("dialog", {name:"Search"});
  const search = drawer.getByRole("searchbox");
  await expect(search).toBeFocused();
  await search.fill("stone");
  const piece = drawer.getByRole("link", {name:"Stone Study"});
  await expect(piece).toBeVisible();
  await search.press("ArrowDown");
  await expect(piece).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(search).toBeFocused();
  await expect(piece).toBeHidden();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/search\?q=stone/);
  await expect(page.getByRole("heading", {name:"Stone Study"})).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("public and contextual palettes have independent light and dark states", async ({page}) => {
  await page.emulateMedia({colorScheme:"light"});
  await page.goto("/");
  const color = () => page.locator("body").evaluate(body => getComputedStyle(body).getPropertyValue("--color-bg-primary").trim());
  const theme = (value: string) => page.evaluate(element => {
    window.dispatchEvent(new CustomEvent("orfate:theme", {detail:element}));
  }, value);
  const appearance = async (value: string) => {
    await page.getByRole("button", {name:"Open menu"}).click();
    await page.locator("[data-appearance]").selectOption(value);
    await page.getByRole("button", {name:"Close menu"}).click();
  };
  await expect(page.locator("body")).toHaveAttribute("data-theme-ready", "");
  await theme("wood");
  expect(await color()).toBe("#F5F2EC");
  await appearance("dark");
  expect(await color()).toBe("#191714");
  await page.goto("/products/stone-study");
  await expect(page.locator("body")).toHaveClass(/\bdm\b/);
  await theme("wood");
  expect(await color()).toBe("#151C13");
  await appearance("light");
  expect(await color()).toBe("#DCDFD8");
  await page.getByRole("button", {name:"Open menu"}).click();
  await page.locator("[data-original-colors]").check();
  expect(await color()).toBe("#F5F2EC");
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual(["orfate.display.v1"]);
});

test("editorial templates and FAQ remain functional with reduced motion", async ({page}) => {
  await page.emulateMedia({reducedMotion:"reduce", colorScheme:"light"});
  await page.goto("/");
  await expect(page.getByRole("button", {name:"Pause"})).toBeHidden();
  await page.getByRole("button", {name:"Next slide"}).click();
  await expect(page.getByRole("link", {name:/Journal Read the journal/})).toBeVisible();
  await expect(page.getByRole("heading", {level:1})).toHaveText(/What you are born with\.\s*What you need now\./);
  await expect(page.getByRole("button", {name:"Slide 2", exact:true})).toHaveAttribute("aria-pressed", "true");
  const shelf = page.getByRole("region", {name:"Five forces, each with a form."});
  await expect(shelf.getByRole("link", {name:"Stone Study"})).toHaveAttribute("href", "/products/stone-study");
  await page.getByRole("button", {name:"Next pieces"}).click();
  await expect.poll(() => shelf.evaluate(element => element.scrollLeft)).toBeGreaterThan(0);
  await page.goto("/pages/faq");
  await page.getByText("Where can I find shipping information?").click();
  await expect(page.getByText("See the store’s shipping policy for delivery information.")).toBeVisible();
  await page.goto("/blogs/journal/notes-on-stone");
  await expect(page.locator("[data-editorial] p").first()).not.toHaveAttribute("style");
  await expect(page.locator("[data-editorial] font")).toHaveCount(0);
  await page.goto("/blogs/journal/interview");
  await expect(page.getByText("An illustrative conversation about working with natural materials.")).toBeVisible();
});

test("homepage has no automated accessibility violations in light or dark mode", async ({page}) => {
  await page.goto("/");
  await expect(page.locator("body")).toHaveAttribute("data-theme-ready", "");
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({colorScheme, reducedMotion:"reduce"});
    if (colorScheme === "dark") await expect(page.locator("body")).toHaveClass(/\bdm\b/);
    const result = await new AxeBuilder({page}).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(result.violations.map(({id, nodes}) => ({id, targets:nodes.map(node => node.target)}))).toEqual([]);
  }
});
