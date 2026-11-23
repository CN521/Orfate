import {expect, test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("a private email link updates preferences without signing in or keeping the token in the URL", async ({page}) => {
  await page.setViewportSize({width:390, height:844});
  const token = "example".repeat(18);
  const initial = {element_changes:true,new_pieces:false,promotions:true};
  const off = {element_changes:false,new_pieces:false,promotions:false};
  await page.route("**/apps/orfate/v1/preferences/email-link", route => {
    const data = route.request().postDataJSON();
    expect(route.request().url()).not.toContain(token);
    expect(data.token).toBe(token);
    if (route.request().method() === "POST") {
      expect(data).toEqual({token});
      return route.fulfill({json:{subscribed:true,emails:initial}});
    }
    expect(route.request().method()).toBe("PATCH");
    expect(data.emails).toEqual(off);
    return route.fulfill({json:{subscribed:false,emails:off}});
  });
  await page.goto("/pages/email-preferences#token=" + token);
  await expect(page).toHaveURL(/\/pages\/email-preferences$/);
  await expect(page.getByRole("checkbox",{name:"Element changes"})).toBeChecked();
  await expect(page.getByRole("checkbox",{name:"Offers and holidays"})).toBeChecked();
  await page.getByRole("button",{name:"Stop all marketing emails"}).click();
  await expect(page.getByRole("status").filter({hasText:"Marketing emails are off."})).toBeVisible();
  await expect(page.getByRole("checkbox",{name:"Element changes"})).not.toBeChecked();
  await expect(page.getByRole("button",{name:"Save email preferences"})).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
});
