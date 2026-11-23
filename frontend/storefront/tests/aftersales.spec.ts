import {expect, test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const order = "OF-" + "A".repeat(32);
const reference = "AS-" + "B".repeat(32);
const fromOrder = "/pages/orders?order=" + order;
const photo = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jxkAAAAAASUVORK5CYII=";
const at = "2026-11-23T00:00:00Z";

test("storefront requests shipping support, validates photo and preserves the key on retry", async ({page}) => {
  await page.setViewportSize({width:390, height:844});
  await page.route("**/apps/orfate/v1/orders/" + order, route => route.fulfill({json:{
    order_no:order, status:"shipped", type:"normal", created_at:at,
    totals:{subtotal_minor:8800,shipping_minor:800,tax_minor:0,discount_minor:0,total_minor:9600,currency:"USD"},
    items:[{item_id:7,title:"Stone Study",paid_minor:8800,can_request_aftersale:true}],
    shipments:[],related_orders:[],status_times:{shipped:at},
  }}));
  const caseItem = {
    aftersale_no:reference, order_no:order, title:"Stone Study", type:"shipping_issue", status:"submitted",
    piece_no:"PACK-00004201", refund_minor:0, currency:"USD", reason:"Box arrived damaged",
    events:[{status:"submitted",at}], evidence:[{mime:"image/jpeg",ticket:"private-fixture-ticket"}],
  };
  let key: string | undefined;
  await page.route("**/apps/orfate/v1/aftersales", route => {
    if (route.request().method() === "GET") return route.fulfill({json:{items:[caseItem], before:null}});
    expect(route.request().postDataJSON()).toEqual({
      order_no:order, item_id:7, type:"shipping_issue", reason:"Box arrived damaged",
      evidence:[{mime:"image/png", content:photo}],
    });
    const requestKey = route.request().headers()["idempotency-key"];
    expect(requestKey).toMatch(/^[a-f0-9-]{36}$/);
    if (!key) {
      key = requestKey;
      return route.fulfill({status:503, json:{error:{code:"service_paused"}}});
    }
    expect(requestKey).toBe(key);
    return route.fulfill({json:caseItem});
  });
  await page.goto(fromOrder);
  await page.getByRole("link",{name:"Request service"}).click();
  await expect(page.getByLabel("Request type")).toHaveValue("shipping_issue");
  await page.getByLabel("Reason").fill("Box arrived damaged");
  await page.getByRole("button",{name:"Submit request"}).click();
  await expect(page.getByText("Attach a photo of the shipping issue.")).toBeVisible();
  await page.getByLabel("Photos or video").setInputFiles({
    name:"fixture.png",mimeType:"image/png",buffer:Buffer.from(photo,"base64"),
  });
  await page.getByRole("button",{name:"Submit request"}).click();
  await expect(page.getByText("This feature is temporarily unavailable.")).toBeVisible();
  await page.getByRole("button",{name:"Submit request"}).click();
  await expect(page.getByRole("heading",{name:reference})).toBeFocused();
  await expect(page.getByRole("listitem").filter({hasText:"Request received"})).toBeVisible();
  await expect(page.getByRole("link",{name:"Photo 1"})).toHaveAttribute("href",
    "/apps/orfate/v1/aftersales/evidence?ticket=private-fixture-ticket");
  await expect(page).toHaveURL(/\?case=AS-[A-F0-9]{32}$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
  await page.getByRole("link",{name:"All requests"}).click();
  await expect(page.getByRole("link",{name:"Shipping issue · Stone Study"})).toBeVisible();
});
