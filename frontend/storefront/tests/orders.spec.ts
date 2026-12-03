import {expect, test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const reference = "OF-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";
const at = "2026-11-23T00:00:00Z";
const summary = {
  order_no:reference,status:"paid",created_at:at,paid_at:at,cancelled_at:null,
  cancellation_reason:null,refund_minor:0,refund_at:null,
  totals:{subtotal_minor:8800,shipping_minor:800,tax_minor:0,discount_minor:0,total_minor:9600,currency:"USD"},
};

test("guests find a minimal order summary using a POST without exposing their email in the URL", async ({page}) => {
  await page.setViewportSize({width:320,height:844});
  const email = "order-fixture@example.test";
  await page.route("**/apps/orfate/v1/orders/lookup", route => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({order_no:reference,email});
    return route.fulfill({json:summary});
  });
  await page.goto("/");
  await page.getByRole("link",{name:"Find an order"}).click();
  await page.getByLabel("Order number").fill(reference.toLowerCase());
  await page.getByLabel("Email used at checkout").fill(email);
  await page.getByRole("button",{name:"Find order"}).click();
  await expect(page.getByRole("heading",{name:reference})).toBeFocused();
  await expect(page.getByText("Paid",{exact:true})).toBeVisible();
  await expect(page).toHaveURL(/\/pages\/order-lookup$/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
});

test("Chinese order details hand off to Shopify using the selected language", async ({page}) => {
  const host = "orfate-fixture.myshopify.com";
  const pending = {...summary,status:"awaiting_payment",paid_at:null,group_no:"fixture",no_price_slip:false,
    can_cancel:false,payment_url:`https://${host}/invoices/test?ref=fixture&locale=en`,
    payment_host:host,payment_due_at:at,status_times:{},items:[],shipments:[],related_orders:[],holding:null};
  await page.route(`**/apps/orfate/v1/orders/${reference}`, route => route.fulfill({json:pending}));
  await page.goto(`/zh-cn/pages/orders?order=${reference}`);
  await expect(page.getByRole("link",{name:"前往 Shopify 付款"})).toHaveAttribute(
    "href", `https://${host}/invoices/test?ref=fixture&locale=zh-CN`,
  );
});

test("the order detail records a holding choice and asks again before accepting a cancellation fee", async ({page}) => {
  const detail = {...summary,group_no:"fixture",no_price_slip:false,can_cancel:true,
    payment_url:null,payment_due_at:null,status_times:{paid:at},
    items:[{title:"Stone Study",variant_title:"Small",recipient:"Me",paid_minor:8800,is_gift:false}],
    shipments:[],related_orders:[],holding:{include_when_delivered:null}};
  let initialKey = "";
  await page.route("**/apps/orfate/v1/orders?page=1", route => route.fulfill({json:{orders:[summary],next_page:null}}));
  await page.route(`**/apps/orfate/v1/orders/${reference}`, route => route.fulfill({json:detail}));
  await page.route(`**/apps/orfate/v1/orders/${reference}/holding`, route => {
    expect(route.request().postDataJSON()).toEqual({include_when_delivered:true});
    return route.fulfill({json:{include_when_delivered:true}});
  });
  await page.route(`**/apps/orfate/v1/orders/${reference}/cancel`, route => {
    const key = route.request().headers()["idempotency-key"]!;
    if (!initialKey) {
      initialKey = key;
      expect(route.request().postDataJSON()).toEqual({});
      return route.fulfill({status:409,json:{error:{code:"cancel_fee_required",details:{fee_minor:500,currency:"USD"}}}});
    }
    expect(key).not.toBe(initialKey);
    expect(route.request().postDataJSON()).toEqual({confirmed_fee_minor:500});
    return route.fulfill({json:{...detail,status:"cancelled",cancelled_at:at,refund_at:at,refund_minor:9100,
      can_cancel:false,holding:null,status_times:{paid:at,cancelled:at}}});
  });
  await page.goto("/pages/orders");
  await page.getByRole("link",{name:reference}).click();
  await expect(page.getByRole("heading",{name:reference})).toBeFocused();
  await page.getByRole("button",{name:"Yes, add my pieces"}).click();
  await expect(page.getByRole("button",{name:"Yes, add my pieces"})).toHaveAttribute("aria-pressed","true");
  await page.getByText("Cancel order",{exact:true}).click();
  await page.getByRole("button",{name:"Confirm cancellation"}).click();
  await expect(page.getByText("This cancellation has a $5.00 fee.")).toBeVisible();
  await page.getByRole("button",{name:"Accept fee and cancel"}).click();
  await expect(page.getByText("Order cancelled.",{exact:true})).toBeVisible();
  await expect(page.getByText(/Refunded \$91.00/)).toBeVisible();
});
