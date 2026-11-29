import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {expect, test} from "@playwright/test";
import type {Page, Response} from "@playwright/test";

test.skip(!process.env.ORFATE_PREVIEW_API_PORT || process.env.ORFATE_PREVIEW_GUEST !== "true",
  "Requires the local guest preview with seeded PostgreSQL, Redis and the storefront API");
test.use({isMobile:true, hasTouch:true, reducedMotion:"reduce"});

const api = "/apps/orfate/v1";
const paymentPage = /\/pages\/payment-preview\?order=OF-[A-F0-9]{32}$/;
const draftCheckout = process.env.ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED === "true";
const draftWorker = process.env.ORFATE_PREVIEW_DRAFT_WORKER_PYTHON;
const guestEmail = "mobile-preview@example.test";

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

async function fillDelivery(page: Page) {
  await page.getByRole("link", {name:"Checkout", exact:true}).tap();
  await page.getByLabel("Email address").fill(guestEmail);
  await page.getByRole("button", {name:"Continue to delivery"}).tap();
  await page.getByLabel("Recipient", {exact:true}).fill("Preview Buyer");
  await page.getByLabel("Street address").fill("717 Fixture Street");
  await page.getByLabel("City", {exact:true}).fill("New York");
  await page.getByLabel("State or province").fill("NY");
  await page.getByLabel("ZIP or postal code").fill("10001");
}

for (const width of [390, 320]) {
  test(`guest purchases a recommended piece in the ${width}px local preview`, async ({page, request}) => {
    test.skip(draftCheckout, "Requires local payment preview");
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
    await fillDelivery(page);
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

test("guest recovers the saved draft after an interrupted checkout and status lookup", async ({page}) => {
  test.skip(!draftCheckout, "Requires local async draft checkout");
  test.setTimeout(75_000);
  await page.setViewportSize({width:390, height:844});
  await page.route("**/*", route => new URL(route.request().url()).hostname === "127.0.0.1"
    ? route.continue()
    : route.abort());
  await page.goto("/products/stone-study");
  await page.getByRole("button", {name:"Add to bag"}).tap();
  await page.getByRole("dialog", {name:"Shopping bag"})
    .getByRole("link", {name:"View shopping bag"}).tap();
  await fillDelivery(page);
  const quoted = nextResponse(page, "/checkout/quote", "POST");
  await page.getByRole("button", {name:"Review order"}).tap();
  const quote = await quoted;
  expect(quote.status()).toBe(200);
  const details = await quote.json();
  await page.getByRole("checkbox", {name:/I confirm that the recipient/}).tap();

  const orders: string[] = [];
  await page.route(`**${api}/checkout`, async route => {
    const response = await route.fetch();
    expect(response.status()).toBe(202);
    const order = await response.json();
    expect(order).toMatchObject({payment_state:"preparing",payment_url:null,totals:details.totals});
    orders.push(order.order_no);
    // The API has committed the order, but the response never reaches the browser.
    await route.abort("internetdisconnected");
  });
  const interrupted = page.getByText(/Your connection was interrupted/);
  await page.getByRole("button", {name:"Continue to payment"}).tap();
  await expect(interrupted).toBeVisible();
  expect(orders).toHaveLength(1);

  let offline = true;
  await page.route(`**${api}/checkout/payment?*`, route => {
    const url = new URL(route.request().url());
    expect(url.searchParams.get("quote_id")).toBe(details.quote_id);
    expect(route.request().headers()["x-orfate-cart-token"]).toBeTruthy();
    return offline ? route.abort("internetdisconnected") : route.continue();
  });
  await page.reload();
  await expect(interrupted).toBeVisible();
  const retry = page.getByRole("button", {name:"Check payment status"});
  await expect(retry).toBeVisible();
  await expect(page.getByRole("button", {name:"Continue to payment"})).toBeHidden();

  offline = false;
  const restoring = nextResponse(page, "/checkout/payment");
  await retry.tap();
  const restored = await restoring;
  expect(restored.status()).toBe(200);
  expect(await restored.json()).toMatchObject({
    order_no:orders[0],payment_state:"preparing",payment_url:null,totals:details.totals,
  });
  await expect(page.getByText("Preparing your payment link…")).toBeVisible();
  if (draftWorker) {
    const orderNo = orders[0]!;
    const host = "orfate-preview.myshopify.com";
    const invoice = `https://${host}/checkouts/worker-preview-${orderNo}`;
    const {stdout} = await promisify(execFile)(
      draftWorker, ["-m","tools.simulate_checkout_draft",orderNo],
      {cwd:new URL("../../../",import.meta.url),timeout:55_000},
    );
    await test.info().attach("simulated draft Worker", {body:stdout,contentType:"text/plain"});
    await expect(retry).toBeVisible();
    const checking = nextResponse(page, "/checkout/payment");
    await retry.tap();
    const ready = await checking;
    expect(ready.status()).toBe(200);
    expect(await ready.json()).toMatchObject({
      order_no:orderNo,payment_state:"ready",payment_host:host,payment_url:invoice,totals:details.totals,
    });
    await expect(page.getByRole("link", {name:"Continue to Shopify payment"})).toHaveAttribute("href",invoice);
    await expect(page).toHaveURL(/\/pages\/checkout$/);

    await page.setViewportSize({width:320, height:844});
    await page.goto("/pages/order-lookup");
    await page.getByLabel("Order number").fill(orderNo);
    const email = page.getByLabel("Email used at checkout");
    const findOrder = page.getByRole("button", {name:"Find order"});
    await email.fill(guestEmail);
    const unconfirmed = nextResponse(page, "/orders/lookup", "POST");
    await findOrder.tap();
    const pending = await unconfirmed;
    expect(pending.status()).toBe(200);
    expect(await pending.json()).toMatchObject({order_no:orderNo,status:"pending_payment",paid_at:null});
    await expect(page.getByText("Awaiting payment", {exact:true})).toBeVisible();

    const {stdout:paymentLog} = await promisify(execFile)(
      draftWorker, ["-m","tools.simulate_checkout_draft",orderNo,"--reconcile-payment"],
      {cwd:new URL("../../../",import.meta.url),timeout:15_000},
    );
    await test.info().attach("simulated payment reconciliation", {body:paymentLog,contentType:"text/plain"});
    const confirmed = nextResponse(page, "/orders/lookup", "POST");
    await findOrder.tap();
    const paid = await confirmed;
    expect(paid.status()).toBe(200);
    expect(paid.request().postDataJSON()).toEqual({order_no:orderNo,email:guestEmail});
    const summary = await paid.json();
    expect(summary).toMatchObject({
      order_no:orderNo,status:"paid",paid_at:expect.any(String),totals:details.totals,
    });
    expect(Object.keys(summary).sort()).toEqual([
      "cancellation_reason","cancelled_at","created_at","order_no","paid_at",
      "refund_at","refund_minor","status","totals","type",
    ]);
    await expect(page.getByRole("heading", {name:orderNo,exact:true})).toBeFocused();
    await expect(page.getByText("Paid", {exact:true})).toBeVisible();
    await expect(page.getByText("$96.00", {exact:true})).toBeVisible();
    await expect(page).toHaveURL(/\/pages\/order-lookup$/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);

    await email.fill("wrong-address@example.test");
    await findOrder.tap();
    await expect(page.getByText("We couldn’t find an order with those details.")).toBeVisible();
    await expect(page.getByRole("heading", {name:orderNo,exact:true})).toHaveCount(0);

    const checked = nextResponse(page, "/checkout/payment");
    await page.goto("/pages/checkout");
    const closed = await checked;
    expect(closed.status()).toBe(200);
    expect(await closed.json()).toMatchObject({order_no:orderNo,payment_state:"paid",payment_url:null});
    await expect(page.getByText("Payment received.", {exact:true})).toBeVisible();
    await expect(page.getByRole("link", {name:"Continue to Shopify payment"})).toHaveCount(0);
  }
  expect(orders).toHaveLength(1);
});
