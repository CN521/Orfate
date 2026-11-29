import {expect,test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("a verified card can be claimed, shows a private notice and can be released", async ({page}) => {
  const piece = "OF-00000001";
  const randomCode = "EVH0-5PBN-EEQ2";
  let held = false;
  await page.route("**/apps/orfate/v1/verify", route => route.fulfill({json:{
    title:"Stone Study", status:"claimable", product_image:null, piece_photo:null,
  }}));
  await page.route("**/apps/orfate/v1/holdings/claim", route => {
    expect(route.request().postDataJSON()).toEqual({piece_no:piece,random_code:randomCode});
    held = true;
    return route.fulfill({json:{status:"held"}});
  });
  await page.route("**/apps/orfate/v1/holdings?page=1", route => route.fulfill({json:{
    next_page:null,givers:[],items:held ? [{
      id:17,title:"Stone Study",piece_no:piece,photo_id:null,source:"gift",
      giver_note:null,giver_profile:null,claim_notice:true,
    }] : [],
  }}));
  await page.route("**/apps/orfate/v1/holdings/17", route => {
    expect(route.request().method()).toBe("DELETE");
    held = false;
    return route.fulfill({json:{released:true}});
  });
  await page.goto("/pages/verify");
  await page.getByLabel("Engraved piece number").fill(piece);
  await page.getByLabel("Card code, part 1 of 3").fill(randomCode);
  await page.getByRole("button",{name:"Verify piece"}).click();
  await page.getByRole("button",{name:"Claim this piece"}).click();
  await expect(page.getByText("Piece claimed.",{exact:true})).toBeVisible();
  await page.getByRole("link",{name:"View my pieces"}).click();
  await expect(page.getByText(/Someone else requested to claim this piece/)).toBeVisible();
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
  await page.locator("summary").filter({hasText:"Release piece"}).click();
  await page.getByRole("button",{name:"Release piece",exact:true}).click();
  await expect(page.getByText("Piece released.",{exact:true})).toBeVisible();
  await expect(page.getByText(/You don’t have any registered pieces/)).toBeVisible();
  await expect(page).toHaveURL(/\/pages\/my-pieces$/);
});
