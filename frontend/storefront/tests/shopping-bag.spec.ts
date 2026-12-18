import {expect,test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const stone = {id:"line-1",product_code:"DEMO-STONE",title:"Stone Study",handle:"stone-study",image:null,
  profile_id:null,recipient_unavailable:false,quantity:1,variant_title:"Small",currency:"USD",price_minor:8800,available:true};
const friend = {id:"pr_friend",name:"Sam",self:false,group:"Family"};
const detail = {attributes:["earth"],recommendation:[],attributeless:false,element:"earth",promotions:[],
  held:false,gifted:false,saved:false,waitlisted_variants:[]};

test("guest add uses the server bag, persists only its token and consumes the token after sign-in", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  let signed = false;
  let count = 0;
  const token = "signed-fixture-token";
  const payloads: unknown[] = [];
  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[]}}));
  await page.route("**/apps/orfate/v1/products/DEMO-STONE/context**", route => route.fulfill({json:detail}));
  await page.route("**/apps/orfate/v1/cart/session", route => route.fulfill({json:{token}}));
  await page.route("**/apps/orfate/v1/cart", route => {
    expect(route.request().headers()["x-orfate-cart-token"]).toBe(token);
    if (route.request().method() === "POST") {
      payloads.push(route.request().postDataJSON());
      count += 1;
    }
    return route.fulfill({json:{authenticated:signed,count,
      items:count ? [{...stone,quantity:count}] : [],recipients:[],totals:[{currency:"USD",amount_minor:count*8800}]}});
  });
  await page.goto("/products/stone-study");
  await expect(page.getByText("Shopping without a recipient")).toBeVisible();
  const add = page.getByRole("button",{name:"Add to bag"});
  await add.click();
  const drawer = page.getByRole("dialog",{name:"Shopping bag"});
  await expect(drawer.getByRole("heading",{name:"No recipient"})).toBeVisible();
  await expect(drawer.getByRole("link",{name:"Stone Study"})).toBeVisible();
  expect(payloads).toEqual([{product_code:"DEMO-STONE",variant_id:"101",quantity:1,profile_id:null}]);
  await expect(page.locator("[data-open-bag]")).toHaveAttribute("aria-label","Shopping bag, 1 item");
  expect(await page.evaluate(() => Object.entries(localStorage))).toEqual([["orfate.guest-bag.v1",token]]);

  signed = true;
  await drawer.getByRole("link",{name:"View shopping bag"}).click();
  await expect(page).toHaveURL(/\/cart$/);
  await expect(page.getByRole("heading",{name:"No recipient"})).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem("orfate.guest-bag.v1"))).toBeNull();
  expect(await new AxeBuilder({page}).analyze().then(result => result.violations)).toEqual([]);
});

test("a product keeps its shopping recipient and favorites can be regrouped and removed", async ({page}) => {
  await page.addInitScript(() => sessionStorage.setItem("orfate.shopping.v1",JSON.stringify({
    mode:"other",profile:"pr_friend",period:"lifetime",
  })));
  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[{...friend,current_available:false}]}}));
  await page.route("**/apps/orfate/v1/products/DEMO-STONE/context**", route => route.fulfill({json:detail}));
  await page.route("**/apps/orfate/v1/cart/session", route => route.fulfill({json:{token:null}}));
  await page.route("**/apps/orfate/v1/cart", route => {
    expect(route.request().postDataJSON()).toEqual({product_code:"DEMO-STONE",variant_id:"101",quantity:1,profile_id:friend.id});
    return route.fulfill({json:{authenticated:true,count:1,items:[{...stone,profile_id:friend.id}],
      recipients:[friend],totals:[{currency:"USD",amount_minor:8800}]}});
  });
  let record = {...stone,id:"favorite-1",profile_id:friend.id as string | null};
  let saved = false;
  await page.route("**/apps/orfate/v1/wishlist", route => {
    const method = route.request().method();
    if (method === "PUT") {
      expect(route.request().postDataJSON()).toEqual({product_code:"DEMO-STONE",profile_id:friend.id,saved:true});
      saved = true;
      return route.fulfill({json:{saved}});
    }
    if (method === "PATCH") {
      expect(route.request().postDataJSON()).toEqual({id:"favorite-1",profile_id:null});
      record = {...record,profile_id:null};
    }
    if (method === "DELETE") saved = false;
    return route.fulfill({json:{items:saved ? [record] : [],recipients:[friend]}});
  });
  await page.goto("/products/stone-study");
  await expect(page.getByText("Shopping for Sam")).toBeVisible();
  await page.getByRole("button",{name:"Save to favorites"}).click();
  await expect(page.getByRole("button",{name:"Remove from favorites"})).toBeVisible();
  await page.getByRole("button",{name:"Add to bag"}).click();
  const drawer = page.getByRole("dialog",{name:"Shopping bag"});
  await expect(drawer.getByRole("heading",{name:"For Sam"})).toBeVisible();
  await drawer.getByRole("button",{name:"Close bag"}).click();
  await expect(page.getByRole("button",{name:"Add to bag"})).toBeFocused();
  await page.getByRole("link",{name:"Favorites",exact:true}).click();
  await expect(page.getByRole("heading",{name:"For Sam"})).toBeVisible();
  await page.getByText("Change recipient",{exact:true}).click();
  await page.getByRole("combobox",{name:"Recipient",exact:true}).selectOption("");
  await page.getByRole("button",{name:"Save recipient"}).click();
  await expect(page.getByRole("heading",{name:"No recipient"})).toBeVisible();
  await page.getByRole("button",{name:"Remove Stone Study from favorites"}).click();
  await expect(page.getByText("You haven’t saved any pieces yet.")).toBeVisible();
});

test("slow bag updates preserve user focus across wait, tab and escape close, plus recipient and remove", async ({page}) => {
  let bagItems = [{...stone, profile_id:friend.id as string | null}];
  let releasePending: (() => void) | null = null;
  const gateNextPatch = () => new Promise<void>(resolve => { releasePending = resolve; });
  let pendingGate: Promise<void> | null = null;

  const currentBag = () => {
    const count = bagItems.reduce((sum, item) => sum + item.quantity, 0);
    const total = bagItems.reduce((sum, item) => sum + item.quantity * item.price_minor, 0);
    return {authenticated:true, count, items:bagItems, recipients:[friend], totals:count ? [{currency:"USD", amount_minor:total}] : []};
  };

  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[{...friend, current_available:false}]}}));
  await page.route("**/apps/orfate/v1/products/DEMO-STONE/context**", route => route.fulfill({json:detail}));
  await page.route("**/apps/orfate/v1/cart/session", route => route.fulfill({json:{token:null}}));
  await page.route("**/apps/orfate/v1/cart", async route => {
    const method = route.request().method();
    if (method === "GET") return route.fulfill({json:currentBag()});
    const body = route.request().postDataJSON() ?? {};
    if (method === "PATCH") {
      if (pendingGate) {
        const wait = pendingGate;
        pendingGate = null;
        await wait;
      }
      bagItems = bagItems.map(item => item.id === body.id
        ? {...item,
            quantity:typeof body.quantity === "number" ? body.quantity : item.quantity,
            profile_id:"profile_id" in body ? body.profile_id : item.profile_id}
        : item);
      return route.fulfill({json:currentBag()});
    }
    if (method === "DELETE") {
      bagItems = bagItems.filter(item => item.id !== body.id);
      return route.fulfill({json:currentBag()});
    }
    return route.fulfill({json:currentBag()});
  });

  await page.goto("/products/stone-study");
  const trigger = page.locator("[data-open-bag]").first();
  const drawer = page.getByRole("dialog",{name:"Shopping bag"});
  const status = drawer.locator("[data-bag-status]");
  const live = drawer.locator("[data-bag-live]");

  await trigger.focus();
  await page.keyboard.press("Enter");
  const quantity = drawer.getByLabel("Quantity", {exact:true});
  await expect(quantity).toBeVisible();

  // 1. Slow quantity update, wait for response -> status focused inside open drawer
  pendingGate = gateNextPatch();
  await quantity.fill("2");
  await drawer.getByRole("button",{name:"Update quantity"}).focus();
  await page.keyboard.press("Enter");
  releasePending!();
  await expect(status).toHaveText("Quantity updated.");
  await expect(status).toBeFocused();
  await expect(quantity).toHaveValue("2");

  // 2A. Slow quantity update, Tab to static drawer link before response -> focus stays on Checkout
  pendingGate = gateNextPatch();
  await quantity.fill("3");
  await drawer.getByRole("button",{name:"Update quantity"}).focus();
  await page.keyboard.press("Enter");
  const checkoutLink = drawer.getByRole("link",{name:"Checkout",exact:true});
  await checkoutLink.focus();
  await expect(checkoutLink).toBeFocused();
  releasePending!();
  await expect(status).toHaveText("Quantity updated.");
  await expect(live).toHaveText("Quantity updated.");
  await expect(quantity).toHaveValue("3");
  await expect(checkoutLink).toBeFocused();

  // 2B. Slow quantity update, Tab to redrawn Remove button before response -> focus stays on redrawn Remove button
  pendingGate = gateNextPatch();
  await quantity.fill("4");
  await drawer.getByRole("button",{name:"Update quantity"}).focus();
  await page.keyboard.press("Enter");
  const removeBtn = drawer.getByRole("button",{name:"Remove Stone Study from bag"});
  await removeBtn.focus();
  await expect(removeBtn).toBeFocused();
  releasePending!();
  await expect(status).toHaveText("Quantity updated.");
  await expect(live).toHaveText("Quantity updated.");
  await expect(quantity).toHaveValue("4");
  await expect(drawer.getByRole("button",{name:"Remove Stone Study from bag"})).toBeFocused();

  // 3. Slow quantity update, Escape closes drawer before response -> drawer stays closed & focus stays on trigger
  pendingGate = gateNextPatch();
  await quantity.fill("5");
  await drawer.getByRole("button",{name:"Update quantity"}).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(trigger).toBeFocused();
  releasePending!();
  await expect(trigger).toHaveAttribute("aria-label","Shopping bag, 5 items");
  await expect(drawer).toBeHidden();
  await expect(trigger).toBeFocused();

  // 4. Re-open drawer: change recipient and remove item announce status inside drawer
  const reopenReload = page.waitForResponse(
    response => response.url().includes("/apps/orfate/v1/cart") && response.request().method() === "GET",
  );
  await page.keyboard.press("Enter");
  await reopenReload;
  await expect(drawer.getByText("Change recipient")).toBeVisible();
  await drawer.getByText("Change recipient").click();
  await drawer.getByRole("combobox",{name:"Recipient",exact:true}).selectOption("");
  await drawer.getByRole("button",{name:"Save recipient"}).focus();
  await page.keyboard.press("Enter");
  await expect(status).toHaveText("Recipient updated.");
  await expect(status).toBeFocused();

  await drawer.getByRole("button",{name:"Remove Stone Study from bag"}).focus();
  await page.keyboard.press("Enter");
  await expect(status).toHaveText("Your bag is empty.");
  await expect(status).toBeFocused();
});

test("delayed shopping-bag chunk still intercepts trigger activation without navigating to /cart", async ({page}) => {
  let releaseChunk: (() => void) | null = null;
  const chunkGate = new Promise<void>(resolve => { releaseChunk = resolve; });

  await page.route("**/assets/page-shopping-bag*.js", async route => {
    await chunkGate;
    await route.continue();
  });
  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[{...friend, current_available:false}]}}));
  await page.route("**/apps/orfate/v1/products/DEMO-STONE/context**", route => route.fulfill({json:detail}));
  await page.route("**/apps/orfate/v1/cart/session", route => route.fulfill({json:{token:null}}));
  await page.route("**/apps/orfate/v1/cart", route => route.fulfill({
    json:{authenticated:true, count:1, items:[{...stone, profile_id:null}], recipients:[], totals:[{currency:"USD", amount_minor:8800}]},
  }));

  await page.goto("/products/stone-study");
  const trigger = page.locator("[data-open-bag]").first();
  const drawer = page.getByRole("dialog",{name:"Shopping bag"});

  await trigger.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/products\/stone-study$/);

  releaseChunk!();
  await expect(drawer.getByLabel("Quantity", {exact:true})).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
  await expect(trigger).toBeFocused();
});

test("failed shopping-bag chunk still falls back to /cart on both in-flight and subsequent activations", async ({page}) => {
  let releaseFirstFailure: (() => void) | null = null;
  const firstFailureGate = new Promise<void>(resolve => { releaseFirstFailure = resolve; });
  let firstRequestHeld = true;

  await page.route("**/assets/page-shopping-bag*.js", async route => {
    if (firstRequestHeld) {
      firstRequestHeld = false;
      await firstFailureGate;
    }
    await route.fulfill({status:500, contentType:"application/javascript", body:"server error"});
  });
  await page.route("**/apps/orfate/v1/listing/people", route => route.fulfill({json:{people:[]}}));
  await page.route("**/apps/orfate/v1/products/DEMO-STONE/context**", route => route.fulfill({json:detail}));
  await page.route("**/apps/orfate/v1/cart/session", route => route.fulfill({json:{token:null}}));
  await page.route("**/apps/orfate/v1/cart", route => route.fulfill({
    json:{authenticated:true, count:0, items:[], recipients:[], totals:[]},
  }));

  // 1. Activate while dynamic import is in-flight, then fails 500 -> pendingTrigger falls back to /cart
  await page.goto("/products/stone-study");
  const trigger = page.locator("[data-open-bag]").first();
  await trigger.focus();
  await page.keyboard.press("Enter");
  releaseFirstFailure!();
  await expect(page).toHaveURL(/\/cart$/);

  // 2. Load product page where chunk immediately returns 500 -> bagFailed allows native /cart navigation
  await page.goto("/products/stone-study");
  const drawer = page.locator("[data-bag-drawer]");
  await expect(drawer).toHaveAttribute("data-bag-ready", "failed");
  await page.locator("[data-open-bag]").first().focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/cart$/);
});
