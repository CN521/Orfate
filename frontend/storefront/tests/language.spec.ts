import {expect, test} from "@playwright/test";

test("the language switch works without JavaScript and preserves the current search", async ({browser, baseURL}) => {
  const context = await browser.newContext({baseURL, javaScriptEnabled:false, viewport:{width:320,height:844}});
  try {
    const page = await context.newPage();
    await page.goto("/search?q=stone");
    await page.getByRole("button", {name:"Change language: 简体中文"}).click();
    await expect(page).toHaveURL(/\/zh-cn\/search\?q=stone$/);
    await expect(page.locator("html")).toHaveAttribute("lang", "zh-CN");
    await expect(page.getByRole("heading", {name:"棕灰天然石手串"})).toBeVisible();
    await page.getByRole("link", {name:"棕灰天然石手串"}).click();
    await expect(page).toHaveURL(/\/zh-cn\/products\/stone-study$/);
    await page.reload();
    await expect(page.getByRole("heading", {name:"棕灰天然石手串"})).toBeVisible();
    await page.getByRole("button", {name:"切换语言: English"}).click();
    await expect(page).toHaveURL(new URL("/products/stone-study", baseURL).href);
    await expect(page.getByRole("heading", {name:"Stone Study"})).toBeVisible();
  } finally {
    await context.close();
  }
});

test("Chinese catalog controls and asynchronous cards keep the same storefront language on mobile", async ({page}) => {
  await page.setViewportSize({width:320,height:844});
  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[]}}));
  await page.route("**/apps/orfate/v1/listing?**", route => route.fulfill({json:{
    sections:{pieces:[{code:"DEMO-STONE",attributes:["earth"],recommendation:[]}]},
    filters:{categories:[],materials:["Natural Stone"],series:[]},
    current_available:false,period:"lifetime",reading_available:false,no_recommendation:false,element:null,
  }}));
  await page.route("**/apps/orfate/v1/products/cards", route => route.fulfill({json:{cards:{
    "DEMO-STONE":{title:"Stone Study",handle:"stone-study",images:[],price_minor:8800,currency:"USD",in_stock:false,materials:["Natural Stone"]},
  }}}));
  await page.goto("/zh-cn/collections/all");
  const card = page.locator("[data-catalog-results] .product-card");
  await expect(card.getByText("天然石",{exact:true})).toBeVisible();
  await expect(card.getByText("土",{exact:true})).toBeVisible();
  await expect(card.getByText("已售罄",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"筛选、排序与视图"}).click();
  await expect(page.getByRole("checkbox",{name:"土",exact:true})).toBeVisible();
  await page.getByRole("button",{name:"关闭筛选"}).click();
  expect(await page.locator("html").evaluate(node => node.scrollWidth)).toBe(320);
  const wordmark = await page.locator(".wordmark").boundingBox();
  const switcher = await page.locator(".language-switch button").boundingBox();
  expect(wordmark).toBeTruthy();
  expect(switcher).toBeTruthy();
  expect(wordmark!.x + wordmark!.width).toBeLessThanOrEqual(switcher!.x);
  await card.getByRole("link",{name:"Stone Study"}).click();
  await expect(page).toHaveURL(/\/zh-cn\/products\/stone-study$/);
  const photo = page.getByRole("button",{name:"放大第 1 张商品图片"});
  await expect(photo).toBeVisible();
  await expect.poll(() => photo.locator("img").evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
});

test("a Chinese order lookup translates errors without changing submitted order details", async ({page}) => {
  const reference = "OF-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";
  const email = "language-test@example.test";
  await page.route("**/apps/orfate/v1/orders/lookup", route => {
    expect(route.request().postDataJSON()).toEqual({order_no:reference,email});
    return route.fulfill({status:404,json:{error:{code:"order_lookup_failed"}}});
  });
  await page.goto("/zh-cn/pages/order-lookup");
  await page.getByLabel("订单号").fill(reference);
  await page.getByLabel("结账时使用的电子邮箱").fill(email);
  await page.getByRole("button",{name:"查询订单"}).click();
  await expect(page.getByText("未找到与这些信息匹配的订单。")).toBeVisible();
  await expect(page).toHaveURL(/\/zh-cn\/pages\/order-lookup$/);
});
