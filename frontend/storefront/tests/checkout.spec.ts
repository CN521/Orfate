import {expect, test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const stone = {
  id:"line-1",product_code:"DEMO-STONE",title:"Stone Study",handle:"stone-study",image:null,
  profile_id:null,recipient_unavailable:false,quantity:1,variant_title:"Small",currency:"USD",
  price_minor:8800,available:true,
};
const address = {
  label:"Checkout",recipient:"Fixture Buyer",line1:"717 Fixture Street",line2:null,
  city:"New York",state:"NY",postal_code:"10001",country:"US",phone:null,
};
const email = "fixture-buyer@example.test";
const totals = {subtotal_minor:8800,shipping_minor:800,tax_minor:0,discount_minor:0,total_minor:9600,currency:"USD"};
const quoteId = "10000000-0000-4000-8000-000000000001";
const orderNo = "OF-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
const order = {
  order_no:orderNo,group_no:"OFG-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
  payment_due_at:"2027-01-01T00:00:00Z",payment_url:`/pages/payment-preview?order=${orderNo}`,
  totals,no_price_slip:false,
};

test("single-address checkout requires confirmation and opens the local payment preview", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  const token = "signed-checkout-fixture";
  let submitted = false;
  await page.addInitScript(value => localStorage.setItem("orfate.guest-bag.v1",value),token);
  await page.route("**/apps/orfate/v1/cart", route => {
    expect(route.request().headers()["x-orfate-cart-token"]).toBe(token);
    expect(route.request().headers()["ngrok-skip-browser-warning"]).toBeUndefined();
    return route.fulfill({json:{authenticated:false,count:1,items:[stone],recipients:[],
      totals:[{currency:"USD",amount_minor:8800}]}});
  });
  await page.route("**/apps/orfate/v1/checkout/quote", route => {
    expect(route.request().postDataJSON()).toEqual({email,address});
    return route.fulfill({json:{quote_id:quoteId,expires_at:"2027-01-01T00:00:00Z",address,
      totals,no_price_slip:false,items:[{...stone,recipient:null,is_gift:false}]}});
  });
  await page.route("**/apps/orfate/v1/checkout", route => {
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    expect(route.request().postDataJSON()).toEqual({quote_id:quoteId,recipients_confirmed:true});
    submitted = true;
    return route.fulfill({json:order});
  });
  await page.route("**/apps/orfate/v1/checkout/preview?*", route => route.fulfill({json:order}));

  await page.goto("/cart");
  await page.getByRole("link",{name:"Checkout",exact:true}).click();
  await page.getByLabel("Email address").fill(email);
  await page.getByRole("button",{name:"Continue to delivery"}).click();
  await page.getByLabel("Recipient",{exact:true}).fill(address.recipient);
  await page.getByLabel("Street address").fill(address.line1);
  await page.getByLabel("City",{exact:true}).fill(address.city);
  await page.getByLabel("State or province").fill(address.state);
  await page.getByLabel("ZIP or postal code").fill(address.postal_code);
  await page.getByRole("button",{name:"Review order"}).click();
  await expect(page.getByRole("heading",{name:"Review order"})).toBeFocused();
  await expect(page.getByText("$96.00",{exact:true})).toBeVisible();
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);

  const confirm = page.getByRole("checkbox",{name:/I confirm that the recipient/});
  const pay = page.getByRole("button",{name:"Continue to payment"});
  await pay.click();
  await expect(confirm).toBeFocused();
  expect(submitted).toBe(false);
  await confirm.check();
  await pay.click();
  await expect(page).toHaveURL(/\/pages\/payment-preview\?order=OF-/);
  await expect(page.getByText(orderNo,{exact:true})).toBeVisible();
  await expect(page.getByText(/does not collect payment/)).toBeVisible();
});

test("ngrok preview sends its API header on shopping bag reads", async ({page}) => {
  await page.addInitScript(() => {
    document.addEventListener("DOMContentLoaded", () => document.body.setAttribute("data-orfate-ngrok-preview", ""), {once:true});
  });
  await page.route("**/apps/orfate/v1/cart", route => {
    expect(route.request().headers()["ngrok-skip-browser-warning"]).toBe("1");
    return route.fulfill({json:{authenticated:false,count:0,items:[],recipients:[],totals:[]}});
  });
  await page.goto("/pages/checkout");
  await expect(page.getByText("Your shopping bag is empty.", {exact:true})).toBeVisible();
});

test("queued checkout survives an interrupted status check after reload and verifies the payment host", async ({page}) => {
  const token = "signed-queued-fixture";
  const host = "orfate-fixture.myshopify.com";
  const invoice = `https://${host}/checkouts/fixture`;
  let posts = 0;
  let interrupted = false;
  let readyUrl: string | undefined;
  await page.addInitScript(value => localStorage.setItem("orfate.guest-bag.v1",value),token);
  await page.route("**/apps/orfate/v1/cart", route => route.fulfill({json:{
    authenticated:false,count:posts ? 0 : 1,items:posts ? [] : [stone],recipients:[],totals:[],
  }}));
  await page.route("**/apps/orfate/v1/checkout/quote", route => route.fulfill({json:{
    quote_id:quoteId,expires_at:"2027-01-01T00:00:00Z",address,totals,no_price_slip:false,
    items:[{...stone,recipient:null,is_gift:false}],
  }}));
  await page.route("**/apps/orfate/v1/checkout", route => {
    posts++;
    return route.fulfill({status:202,json:{...order,payment_state:"preparing",payment_url:null}});
  });
  await page.route("**/apps/orfate/v1/checkout/payment?*", route => {
    expect(route.request().method()).toBe("GET");
    expect(route.request().headers()["x-orfate-cart-token"]).toBe(token);
    expect(new URL(route.request().url()).searchParams.get("quote_id")).toBe(quoteId);
    if (interrupted) return route.abort("internetdisconnected");
    return route.fulfill({json:{...order,payment_state:readyUrl ? "ready" : "preparing",
      payment_host:host,payment_url:readyUrl ?? null}});
  });
  await page.goto("/pages/checkout");
  await page.getByLabel("Email address").fill(email);
  await page.getByRole("button",{name:"Continue to delivery"}).click();
  await page.getByLabel("Recipient",{exact:true}).fill(address.recipient);
  await page.getByLabel("Street address").fill(address.line1);
  await page.getByLabel("City",{exact:true}).fill(address.city);
  await page.getByLabel("State or province").fill(address.state);
  await page.getByLabel("ZIP or postal code").fill(address.postal_code);
  await page.getByRole("button",{name:"Review order"}).click();
  await page.getByRole("checkbox",{name:/I confirm that the recipient/}).check();
  await page.getByRole("button",{name:"Continue to payment"}).click();
  await expect(page.getByText("Preparing your payment link…")).toBeVisible();
  await expect(page.getByRole("button",{name:"Continue to payment"})).toBeHidden();
  interrupted = true;
  await page.reload();
  const check = page.getByRole("button",{name:"Check payment status"});
  await expect(page.getByText(/Your connection was interrupted/)).toBeVisible();
  await expect(check).toBeVisible();
  await check.click();
  await expect(page.getByText(/Your connection was interrupted/)).toBeVisible();
  await expect(check).toBeEnabled();
  await expect(check).toBeFocused();
  interrupted = false;
  readyUrl = `https://${host}.example.test/checkout`;
  await check.click();
  await expect(page.getByText("The payment link is unavailable.")).toBeVisible();
  await expect(page.getByRole("link",{name:"Continue to Shopify payment"})).toHaveCount(0);
  readyUrl = invoice;
  await check.click();
  const payment = page.getByRole("link",{name:"Continue to Shopify payment"});
  await expect(payment).toHaveAttribute("href",invoice + "?locale=en");
  await expect(payment).toBeFocused();
  expect(posts).toBe(1);
});

test("checkout returns to contact when the saved quote has no order", async ({page}) => {
  const resumeKey = "orfate.checkout-payment.v1";
  await page.addInitScript(({key,id}) => sessionStorage.setItem(key,id), {key:resumeKey,id:quoteId});
  await page.route("**/apps/orfate/v1/checkout/payment?*", route => route.fulfill({
    status:404,json:{error:{code:"not_found"}},
  }));
  await page.route("**/apps/orfate/v1/cart", route => route.fulfill({json:{
    authenticated:false,count:1,items:[stone],recipients:[],totals:[],
  }}));
  await page.goto("/pages/checkout");
  await expect(page.getByRole("heading",{name:"Contact"})).toBeFocused();
  await expect(page.getByRole("list",{name:"Checkout progress"})).toBeVisible();
  expect(await page.evaluate(key => sessionStorage.getItem(key),resumeKey)).toBeNull();
});
