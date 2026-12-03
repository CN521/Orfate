import {execFile} from "node:child_process";
import {promisify} from "node:util";
import {expect, test} from "@playwright/test";

const port = process.env.ORFATE_PREVIEW_API_PORT;
const paymentPython = process.env.ORFATE_PREVIEW_PAYMENT_PYTHON;
test.use({reducedMotion: "reduce"});
test.skip(
  !port || !paymentPython || process.env.ORFATE_PREVIEW_GUEST === "true",
  "Requires the signed customer preview with seeded PostgreSQL, Redis, API and payment worker",
);

test("a signed customer orders a recommended piece and sees the simulated payment", async ({page, request}) => {
  const api = "/apps/orfate/v1";
  await expect.poll(async () => (await request.get(api + "/me")).status()).toBe(200);
  const account = await request.patch(api + "/me", {
    headers: {"Idempotency-Key": "preview-recommend-checkout-account"},
    data: {display_name: "Preview Buyer", handle: "preview_buyer"},
  });
  expect(account.ok()).toBeTruthy();
  const reading = await request.post(api + "/readings", {
    headers: {"Idempotency-Key": "preview-recommend-checkout-reading"},
    data: {birth: {year: 1990, month: 6, day: 12, time_precision: "exact", hour: 12,
      minute: 10, place_id: "us-new-york", gender: "female"}},
  });
  expect(reading.ok()).toBeTruthy();
  const profile = (await reading.json()).profile_id;

  await page.goto("/pages/my-home");
  await page.getByRole("link", {name: "View reading"}).click();
  await expect(page.getByRole("heading", {name: /Your reading points to Metal/})).toBeVisible();
  await page.getByRole("link", {name: "See pieces in this reading"}).click();
  const piece = page.getByRole("link").filter({
    has: page.getByRole("heading", {name: "Mist Stone Bracelet", exact: true}),
  });
  await expect(piece).toBeVisible();
  const recommendedCard = page.getByRole("article").filter({has: piece});
  await expect(recommendedCard.getByText(/In your reading/)).toBeVisible();
  await expect(recommendedCard.locator("img")).toHaveAttribute("src", "/preview/stone-bracelet.webp");
  const shoppingMode = () => page.evaluate(() => JSON.parse(sessionStorage.getItem("orfate.shopping.v1") ?? "{}").mode);
  expect(await shoppingMode(), "listing recipient mode").toBe("self");
  // A rendered recommendation must retain its recipient if another storefront action overwrites the stored mode.
  await page.evaluate(() => sessionStorage.setItem("orfate.shopping.v1", JSON.stringify({
    mode: "all_attributed", period: "lifetime",
  })));
  const productContext = page.waitForResponse(reply =>
    new URL(reply.url()).pathname === api + "/products/DEMO-SILVER/context",
  );
  await piece.press("Enter");
  const productResponse = await productContext;
  expect(new URL(productResponse.url()).searchParams.get("mode"), "product recipient mode").toBe("self");
  await expect(page.getByRole("heading", {name: "Mist Stone Bracelet", exact: true})).toBeVisible();
  const photo = page.locator("[data-product-hero] img");
  await expect(photo).toHaveAttribute("src", "/preview/stone-bracelet.webp");
  await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await expect(page.getByText("Shopping for me", {exact: true})).toBeVisible();
  await expect(page.getByText(/In your reading/)).toBeVisible();
  const added = page.waitForResponse(reply =>
    new URL(reply.url()).pathname === api + "/cart" && reply.request().method() === "POST",
  );
  await page.getByRole("button", {name: "Add to bag"}).click();
  expect((await added).request().postDataJSON()).toMatchObject({profile_id: profile});
  const bag = page.getByRole("dialog", {name: "Shopping bag"});
  await expect(bag.getByRole("link", {name: "Mist Stone Bracelet"})).toBeVisible();
  await bag.getByRole("link", {name: "Checkout", exact: true}).click();
  await page.getByLabel("Email address").fill("recommendation-preview@example.test");
  await page.getByRole("button", {name: "Continue to delivery"}).click();
  await page.getByLabel("Recipient", {exact: true}).fill("Preview Buyer");
  await page.getByLabel("Street address").fill("717 Fixture Street");
  await page.getByLabel("City", {exact: true}).fill("Portland");
  await page.getByLabel("State or province").fill("OR");
  await page.getByLabel("ZIP or postal code").fill("97204");
  const quote = page.waitForResponse(reply =>
    new URL(reply.url()).pathname === api + "/checkout/quote" && reply.request().method() === "POST",
  );
  await page.getByRole("button", {name: "Review order"}).click();
  const response = await quote;
  expect(response.ok()).toBeTruthy();
  const quoted = await response.json();
  expect(quoted.totals).toMatchObject({
    currency: "USD", subtotal_minor: 10800, shipping_minor: 800, total_minor: 11600,
  });
  await expect(page.getByRole("heading", {name: "Review order"})).toBeVisible();
  await expect(page.getByText("$116.00", {exact: true})).toBeVisible();

  await page.getByRole("checkbox", {name: /I confirm that the recipient/}).check();
  const checkout = page.waitForResponse(reply =>
    new URL(reply.url()).pathname === api + "/checkout" && reply.request().method() === "POST",
  );
  await page.getByRole("button", {name: "Continue to payment"}).click();
  const submitted = await checkout;
  expect(submitted.ok()).toBeTruthy();
  await expect(page).toHaveURL(/\/pages\/payment-preview\?order=OF-[A-F0-9]{32}$/);
  const orderNumber = new URL(page.url()).searchParams.get("order")!;
  await expect(page.getByRole("heading", {name: "Payment preview"})).toBeVisible();
  await expect(page.getByText(orderNumber, {exact: true})).toBeVisible();

  const idempotencyKey = submitted.request().headers()["idempotency-key"];
  expect(idempotencyKey).toBeTruthy();
  const replay = await request.post(api + "/checkout", {
    headers: {"Idempotency-Key": idempotencyKey},
    data: {quote_id: quoted.quote_id, recipients_confirmed: true},
  });
  expect(replay.ok()).toBeTruthy();
  expect((await replay.json()).order_no).toBe(orderNumber);
  const listing = await request.get(api + "/orders");
  expect(listing.ok()).toBeTruthy();
  expect((await listing.json()).orders).toMatchObject([
    {order_no: orderNumber, status: "pending_payment"},
  ]);

  await page.getByRole("link", {name: "View your orders", exact: true}).click();
  await page.getByRole("link", {name: orderNumber, exact: true}).click();
  await expect(page.getByText("Awaiting payment", {exact: true})).toBeVisible();
  await expect(page.getByRole("heading", {name: "Mist Stone Bracelet", exact: true})).toBeVisible();
  await expect(page.getByText("$116.00", {exact: true})).toBeVisible();

  await promisify(execFile)(
    paymentPython!, ["-m", "tools.simulate_order_payment", orderNumber, "--port", port!],
    {cwd: new URL("../../../", import.meta.url), timeout: 12_000},
  );
  await expect.poll(async () => {
    const detail = await request.get(api + "/orders/" + orderNumber);
    return detail.ok() ? (await detail.json()).status : detail.status();
  }, {timeout: 12_000}).toBe("paid");
  await page.reload();
  await expect(page.getByText("Paid", {exact: true})).toBeVisible();
  await expect(page.getByText("$116.00", {exact: true})).toBeVisible();
  await expect(page.getByRole("link", {name: /Open payment preview|Continue to Shopify payment/})).toHaveCount(0);
});
