import {expect, test} from "@playwright/test";
import type {Page, Response} from "@playwright/test";

test.skip(!process.env.ORFATE_PREVIEW_API_PORT || process.env.ORFATE_PREVIEW_GUEST !== "true",
  "Requires the local guest preview with seeded PostgreSQL, Redis and the storefront API");
test.use({isMobile:true, hasTouch:true, reducedMotion:"reduce"});

const api = "/apps/orfate/v1";
const paymentPage = /\/pages\/payment-preview\?order=OF-[A-F0-9]{32}$/;

function nextResponse(page: Page, path: string, method = "GET"): Promise<Response> {
  return page.waitForResponse(response => new URL(response.url()).pathname === api + path
    && response.request().method() === method);
}

async function fitsScreen(page: Page) {
  expect(await page.evaluate(() => {
    const root = document.documentElement;
    return root.scrollWidth - root.clientWidth;
  })).toBeLessThanOrEqual(1);
}

for (const width of [390, 320]) {
  test(`guest purchases a recommended piece in the ${width}px local preview`, async ({page, request}) => {
    test.setTimeout(90_000);
    await page.setViewportSize({width, height:844});
    await page.route("**/*", route => new URL(route.request().url()).hostname === "127.0.0.1"
      ? route.continue()
      : route.abort());

    await page.goto("/pages/reading");
    await page.getByRole("button", {name:"Start my reading"}).tap();
    await page.getByRole("button", {name:"Continue", exact:true}).tap();
    await page.getByLabel("Birth date").fill("1990-06-12");
    await page.getByLabel("Birth time", {exact:true}).selectOption("exact");
    await page.getByLabel("Hour (0–23)").fill("12");
    await page.getByLabel("Minute (0–59)").fill("10");
    await page.getByLabel("Birth country or region").selectOption("US");
    await page.getByLabel("Birth city").selectOption("us-new-york");
    await page.getByLabel("Sex recorded at birth").selectOption("female");
    await fitsScreen(page);
    const calculated = nextResponse(page, "/readings", "POST");
    await page.getByRole("button", {name:"Calculate my reading"}).tap();
    const reading = await calculated;
    expect(reading.ok()).toBe(true);
    const {reading_id, guest_code} = await reading.json();
    const result = page.getByRole("heading", {name:/Your reading points to/});
    await expect(result).toBeFocused();
    await expect(page).toHaveURL(new RegExp(`\\?reading=${reading_id}$`));
    await fitsScreen(page);

    const recommended = nextResponse(page, "/listing");
    await page.getByRole("button", {name:"See pieces in this reading"}).tap();
    const listing = await recommended;
    expect(listing.ok()).toBe(true);
    expect(listing.request().headers()["x-orfate-guest-code"]).toBe(guest_code);
    const piece = page.locator("[data-reading-result] a[href*='/products/']").first();
    await expect(piece).toBeVisible();
    const title = await piece.innerText();
    await piece.tap();
    await expect(page.getByRole("heading", {name:title, exact:true})).toBeVisible();
    await fitsScreen(page);
    await page.getByRole("button", {name:"Add to bag"}).tap();
    const bag = page.getByRole("dialog", {name:"Shopping bag"});
    await expect(bag.getByRole("link", {name:title, exact:true})).toBeVisible();
    await bag.getByRole("link", {name:"View shopping bag"}).tap();
    await expect(page.getByRole("link", {name:title, exact:true})).toBeVisible();
    await fitsScreen(page);
    await page.getByRole("link", {name:"Checkout", exact:true}).tap();
    await page.getByLabel("Email address").fill("mobile-preview@example.test");
    await page.getByRole("button", {name:"Continue to delivery"}).tap();
    await page.getByLabel("Recipient", {exact:true}).fill("Preview Buyer");
    await page.getByLabel("Street address").fill("717 Fixture Street");
    await page.getByLabel("City", {exact:true}).fill("New York");
    await page.getByLabel("State or province").fill("NY");
    await page.getByLabel("ZIP or postal code").fill("10001");
    await fitsScreen(page);
    const quoted = nextResponse(page, "/checkout/quote", "POST");
    await page.getByRole("button", {name:"Review order"}).tap();
    const quote = await quoted;
    expect(quote.ok()).toBe(true);
    const details = await quote.json();
    const expectedTotal = new Intl.NumberFormat("en-US", {style:"currency",currency:"USD"})
      .format(details.totals.total_minor / 100);
    await expect(page.getByRole("heading", {name:"Review order"})).toBeFocused();
    await expect(page.getByText(expectedTotal, {exact:true})).toBeVisible();
    await fitsScreen(page);
    const confirmation = page.getByRole("checkbox", {name:/I confirm that the recipient/});
    const pay = page.getByRole("button", {name:"Continue to payment"});
    await pay.tap();
    await expect(confirmation).toBeFocused();
    await confirmation.tap();
    const submitted = nextResponse(page, "/checkout", "POST");
    await pay.tap();
    const checkout = await submitted;
    expect(checkout.ok()).toBe(true);
    const cartToken = checkout.request().headers()["x-orfate-cart-token"];
    expect(cartToken).toBeTruthy();
    await expect(page).toHaveURL(paymentPage);
    const orderNo = new URL(page.url()).searchParams.get("order")!;
    await expect(page.getByText(orderNo, {exact:true})).toBeVisible();
    await expect(page.getByText(expectedTotal, {exact:true})).toBeVisible();
    await fitsScreen(page);

    const statusUrl = `${api}/checkout/payment?quote_id=${details.quote_id}`;
    const status = await request.get(statusUrl, {headers:{"X-Orfate-Cart-Token":cartToken}});
    expect(status.status()).toBe(200);
    expect(await status.json()).toMatchObject({order_no:orderNo, totals:details.totals});
    const anonymous = await request.get(statusUrl);
    expect(anonymous.status()).toBe(409);
    expect(await anonymous.json()).toMatchObject({error:{code:"cart_token_invalid"}});
  });
}
