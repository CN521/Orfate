import { expect, test } from "@playwright/test";

test("onboarding is required, errors retain entries, and only changed fields are submitted", async ({page}) => {
  await page.setViewportSize({width:390, height:844});
  let account = {
    complete:false, display_name:null as string | null, handle:null as string | null,
    remaining_changes:{display_name:3, handle:3},
  };
  const submitted: Array<{payload:Record<string, string>; key:string | undefined}> = [];
  await page.route("**/apps/orfate/v1/me", async route => {
    if (route.request().method() === "GET") {
      await route.fulfill({json:account});
      return;
    }
    const payload = route.request().postDataJSON();
    submitted.push({payload, key:route.request().headers()["idempotency-key"]});
    if (submitted.length === 1) {
      await route.fulfill({status:503, json:{error:{code:"service_paused"}}});
      return;
    }
    if (payload.handle === "name.taken") {
      await route.fulfill({status:409, json:{error:{code:"handle_taken",details:{field:"handle"}}}});
      return;
    }
    const remaining = account.complete ? {display_name:2, handle:3} : account.remaining_changes;
    account = {...account, ...payload, complete:true, remaining_changes:remaining};
    await route.fulfill({json:account});
  });
  await page.goto("/pages/account-details");
  const dialog = page.getByRole("dialog", {name:"Complete your profile"});
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Display name").fill("Jane");
  await dialog.getByLabel("Custom ID").fill("name.taken");
  await dialog.getByRole("button", {name:"Save details"}).click();
  await expect(dialog.getByText("This feature is temporarily unavailable.")).toBeVisible();
  await dialog.getByRole("button", {name:"Save details"}).click();
  await expect(dialog.getByText("This custom ID is already in use.")).toBeVisible();
  expect(submitted[0].key).toBeTruthy();
  expect(submitted[1].key).toBe(submitted[0].key);
  await expect(dialog.getByLabel("Custom ID")).toBeFocused();
  await dialog.getByLabel("Custom ID").fill("jane.stone");
  await dialog.getByRole("button", {name:"Save details"}).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Account details saved.")).toBeVisible();
  expect(submitted[2].key).not.toBe(submitted[1].key);
  await page.getByLabel("Display name").fill("Jane Doe");
  await page.getByRole("button", {name:"Save details"}).click();
  await expect(page.getByText("Changes left this year: 2")).toBeVisible();
  expect(submitted.at(-1)?.payload).toEqual({display_name:"Jane Doe"});
  await page.reload();
  await expect(page.getByLabel("Display name")).toHaveValue("Jane Doe");
});
