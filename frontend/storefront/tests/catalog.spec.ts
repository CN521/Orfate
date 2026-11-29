import {expect, test} from "@playwright/test";

const item = (code: string, attributes: string[], recommendation: string[] = []) => ({code, attributes, recommendation});
const stone = item("DEMO-STONE", ["earth"], ["lifetime"]);
const ember = item("DEMO-EMBER", ["fire"]);
const ribbon = item("DEMO-RIBBON", []);
const catalogCards = {
  "DEMO-STONE":{title:"Stone Study", handle:"stone-study", images:[], price_minor:8800, currency:"USD", in_stock:true,
    materials:["Stone"], promotion:{title:"Early access", condition:"Online only"}, has_unavailable_variant:true},
  "DEMO-EMBER":{title:"Ember Study", handle:"ember-study", images:[], price_minor:9600, currency:"USD", in_stock:true},
  "DEMO-RIBBON":{title:"Ribbon Wrap", handle:"ribbon-wrap", images:[], price_minor:2400, currency:"USD", in_stock:true},
};

test("listing keeps sections, supports mobile filters and suppresses the unmatched marker", async ({page}) => {
  await page.setViewportSize({width:390, height:844});
  await page.route("**/apps/orfate/v1/listing**", route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/people")) return route.fulfill({json:{people:[
      {id:"P-MINE", name:"Me", self:true, current_available:false},
      {id:"P-FRIEND", name:"Sam", self:false, current_available:true},
    ]}});
    return route.fulfill({json:{
      sections:{
        recommended:[stone], attributeless:url.searchParams.get("materials") ? [] : [ribbon], unmatched:[ember],
      },
      filters:{materials:["Stone"], series:[], categories:["Jewelry"]},
      current_available:false, period:"lifetime", reading_available:true, no_recommendation:false, element:"earth",
    }});
  });
  await page.route("**/apps/orfate/v1/products/cards", route => route.fulfill({json:{cards:catalogCards}}));
  await page.route("**/apps/orfate/v1/products/DEMO-EMBER/context**", route => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("profile_id")).toBe("P-FRIEND");
    expect(query.get("from_unmatched")).toBe("true");
    return route.fulfill({json:{
      attributes:["fire"], recommendation:[], attributeless:false, element:"fire", promotions:[],
      held:false, gifted:false, saved:false, waitlisted_variants:[],
    }});
  });
  await page.goto("/collections/all");
  await expect(page.getByRole("button", {name:"Current", exact:true})).toBeDisabled();
  await expect(page.getByRole("heading", {name:"Stone Study"})).toBeVisible();
  const first = page.locator("[data-catalog-results] .product-card").first();
  await expect(first.locator(".product-material")).toHaveText("Stone");
  await expect(first.locator(".product-promotion")).toHaveText("Early access · Online only");
  await expect(first.locator(".product-stock")).toHaveText("Some options are sold out");
  await expect(page.getByRole("heading", {name:"Ember Study"})).toBeHidden();
  await page.getByRole("button", {name:"Browse other pieces"}).click();
  await expect(page.getByRole("heading", {name:"Ember Study"})).toBeVisible();
  await page.getByRole("button", {name:"Hide other pieces"}).click();
  await expect(page.getByRole("heading", {name:"Ember Study"})).toBeHidden();
  await page.getByRole("button", {name:"For someone else"}).click();
  await page.getByRole("button", {name:"Sam", exact:true}).click();
  await expect(page.getByRole("heading", {name:"Ember Study"})).toBeHidden();
  await page.getByRole("button", {name:"Filters, sort and view"}).click();
  await page.getByRole("checkbox", {name:"Stone", exact:true}).check();
  await page.getByRole("button", {name:"Apply filters"}).click();
  await expect(page.getByRole("button", {name:"Remove Stone filter"})).toBeVisible();
  await expect(page.getByRole("heading", {name:"Ribbon Wrap"})).toBeHidden();
  await page.getByRole("button", {name:"Browse other pieces"}).click();
  await page.getByRole("link", {name:"Ember Study"}).click();
  await expect(page.getByText("Shopping for Sam")).toBeVisible();
  await expect(page.locator("body")).toHaveClass(/\bth-fire\b/);
  await expect(page.locator("[data-piece-marker]")).toBeHidden();
  await page.getByRole("radio", {name:/Large/}).check();
  await expect(page.getByRole("button", {name:"Sold out"})).toBeDisabled();
  await expect(page.getByRole("button", {name:"Notify me when available"})).toBeVisible();
  await expect(page.locator("form.shopify-product-form")).toHaveAttribute("action", "/cart/add");
});

test("catalog enrichment preserves Shopify's native search order", async ({page}) => {
  await page.route("**/apps/orfate/v1/products/context**", route => {
    expect(route.request().postDataJSON()).toEqual({codes:["DEMO-STONE","DEMO-EMBER"]});
    return route.fulfill({json:{products:{"DEMO-EMBER":ember, "DEMO-STONE":stone}}});
  });
  await page.goto("/search?q=study");
  await expect(page.getByText("In your reading · Lifetime")).toBeVisible();
  await expect(page.locator(".product-card h3")).toHaveText(["Stone Study", "Ember Study"]);
});


test("a partial grid row and section divider consume separate rows", async ({page}) => {
  await page.setViewportSize({width:1280, height:900});
  const ranked = Array.from({length:46}, (_, index) => item(`DEMO-${index + 1}`, ["earth"], ["lifetime"]));
  await page.route("**/apps/orfate/v1/listing**", route => {
    if (new URL(route.request().url()).pathname.endsWith("/people")) {
      return route.fulfill({json:{people:[{id:"P-MINE",name:"Me",self:true,current_available:false}]}});
    }
    return route.fulfill({json:{
      sections:{recommended:ranked,attributeless:[ribbon],unmatched:[]},
      filters:{materials:[],series:[],categories:[]},
      current_available:false,period:"lifetime",reading_available:true,no_recommendation:false,element:"earth",
    }});
  });
  await page.route("**/apps/orfate/v1/products/cards", route => {
    const codes = route.request().postDataJSON().codes as string[];
    return route.fulfill({json:{cards:Object.fromEntries(codes.map(code => [
      code, code === ribbon.code ? catalogCards["DEMO-RIBBON"] : {...catalogCards["DEMO-STONE"],title:code},
    ]))}});
  });
  await page.goto("/collections/all");
  await expect(page.locator("[data-catalog-results] .product-card")).toHaveCount(46);
  await expect(page.getByRole("heading",{name:"Pieces without an element"})).toBeHidden();
  await page.getByRole("button",{name:"Next",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Ribbon Wrap"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Pieces without an element"})).toBeVisible();
  await expect(page).toHaveURL(/\/collections\/all$/);
});
