import {expect,test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jG1sAAAAASUVORK5CYII=","base64");
const token = "G".repeat(80);

test("QR entry, checksum feedback and anonymous verification work without placing the code in a request URL", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  const sent: unknown[] = [];
  const errors: string[] = [];
  page.on("pageerror",error => errors.push(error.message));
  await page.route("**/apps/orfate/v1/verify", route => {
    sent.push(route.request().postDataJSON());
    expect(new URL(route.request().url()).search).toBe("");
    if (sent.length === 1) return route.fulfill({
      status:404,json:{error:{code:"verify_failed",message:"Check your inputs.",details:{}}},
    });
    return route.fulfill({json:{title:"Stone Study",product_image:"/preview/verification-cover.png",
      piece_photo:`/apps/orfate/v1/verify/photo?ticket=${token}`,status:"already_held"}});
  });
  await page.route("**/preview/verification-cover.png", route => route.fulfill({body:png,contentType:"image/png"}));
  await page.route("**/apps/orfate/v1/verify/photo?ticket=*", route => route.fulfill({body:png,contentType:"image/png"}));
  await page.goto("/pages/verify?code=evho%205pbn%20eeq2");
  await expect(page).toHaveURL(/\/pages\/verify$/);
  const form = page.locator("[data-verify-form]");
  const code = form.getByLabel("Card code, part 1 of 3");
  const middle = form.getByLabel("Card code, part 2 of 3");
  const last = form.getByLabel("Card code, part 3 of 3");
  await expect(code).toHaveValue("EVH0");
  await expect(middle).toHaveValue("5PBN");
  await expect(last).toHaveValue("EEQ2");
  await expect(page.locator("head meta[name=referrer]")).toHaveAttribute("content","no-referrer");
  await expect(form.getByLabel("Engraved piece number")).toHaveValue("");
  await expect(page.locator("[data-verify-status]")).toHaveText(/Card code added/);
  expect(sent).toHaveLength(0);

  await form.getByLabel("Engraved piece number").fill(" of – 00000021 ");
  await code.fill("evho 5pbn eeq3");
  await form.getByRole("button",{name:"Verify piece",exact:true}).click();
  await expect(page.getByText("Check the 12-character code on the card.")).toBeVisible();
  await expect(code).toBeFocused();
  expect(sent).toHaveLength(0);

  await code.fill("evho 5pbn eeq2");
  await expect(last).toBeFocused();
  await form.getByRole("button",{name:"Verify piece",exact:true}).click();
  await expect(page.getByText(/We couldn’t verify the piece/)).toBeVisible();
  expect(sent).toEqual([{piece_no:"OF-00000021",random_code:"EVH0-5PBN-EEQ2"}]);

  await form.getByRole("button",{name:"Verify piece",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Stone Study",exact:true})).toBeFocused();
  await expect(page.getByText("This piece has a registered owner.")).toBeVisible();
  await expect(page.getByRole("img",{name:"Photograph of this individual Stone Study"})).toBeVisible();
  await expect(page.getByRole("img",{name:"Product photo of Stone Study"})).toBeVisible();
  await page.getByRole("button", {name:/Enlarge photograph of this individual/}).click();
  const viewer = page.getByRole("dialog", {name:"Photo viewer"});
  await expect(viewer).toBeVisible();
  await expect(viewer.getByRole("img")).toHaveAttribute("referrerpolicy", "no-referrer");
  await viewer.getByRole("button", {name:"Close photo"}).click();
  await expect(viewer).toBeHidden();
  await expect(code).toHaveValue("");
  await expect(middle).toHaveValue("");
  await expect(last).toHaveValue("");
  expect(errors).toEqual([]);
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
});

test("a fragment carries only the card code and a conflicting QR value is discarded", async ({page}) => {
  await page.goto("/pages/verify#code=EVH0-5PBN-EEQ2");
  const form = page.locator("[data-verify-form]");
  await expect(form.getByLabel("Card code, part 1 of 3")).toHaveValue("EVH0");
  await expect(form.getByLabel("Card code, part 3 of 3")).toHaveValue("EEQ2");
  await expect(page).toHaveURL(/\/pages\/verify$/);
  await page.goto("/pages/verify?code=EVH0-5PBN-EEQ2#code=0000-0000-0000");
  await expect(form.getByRole("button",{name:"Verify piece",exact:true})).toBeEnabled();
  await expect(form.getByLabel("Card code, part 1 of 3")).toHaveValue("");
  await expect(page).toHaveURL(/\/pages\/verify$/);
});
