import { expect, test } from "@playwright/test";

const id = "cbebec38-7e2d-47bf-bcf9-6d7eff7e5f76";
const code = "77YT-84ER-9NS4-HA0X";
const vector = {wood:12, fire:14, earth:24, metal:35, water:15};
const result = {
  reading_id:id,
  guest_code:code,
  guest_expires_at:"2027-01-15T00:00:00Z",
  reading:{
    mode:"robust", no_recommendation:false,
    chart:{pillars:["A","B","C","D"], pillar_alternatives:[["A"],["B"],["C"],["D","E"]]},
    chart_composition:{center:vector},
    judgement:{tiers_display:{wood:"xi", fire:"ji", earth:"xian", metal:"yong", water:"uncertain"}},
    natal_demand:vector, current_demand:null,
  },
};

test("guest can select a district, calculate by hour and reopen without putting birth data in the URL", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  let sent: Record<string, unknown> | undefined;
  await page.route("**/apps/orfate/v1/**", async route => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname.endsWith("/reading-relationships")) {
      await route.fulfill({status:401,json:{error:{code:"login_required"}}});
    } else if (url.pathname.endsWith("/places")) {
      const places = url.searchParams.has("parent")
        ? [{id:"cn-beijing-dongcheng",label:"Dongcheng, Beijing",country:"CN",district_available:false}]
        : [{id:"cn-beijing",label:"Beijing",country:"CN",district_available:true}];
      await route.fulfill({json:{places}});
    } else if (req.method() === "POST") {
      sent = req.postDataJSON();
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      await route.fulfill({json:result});
    } else if (req.headers()["x-orfate-guest-code"] === code) {
      const {guest_code:_guestCode,...reopened} = result;
      await route.fulfill({json:reopened});
    } else {
      await route.fulfill({status:404, json:{error:{code:"not_found"}}});
    }
  });
  await page.goto("/pages/reading?return_to=%2Fpages%2Fabout");
  await expect(page.getByRole("link", {name:"Leave reading"})).toHaveAttribute("href", /\/pages\/about$/);
  await page.getByRole("button", {name:"Start my reading"}).click();
  await page.getByRole("button", {name:"Someone else", exact:true}).click();
  await page.getByLabel("Name", {exact:true}).fill("Sample Relative");
  await page.getByLabel("Relationship").selectOption("new");
  await page.getByLabel("New tag").fill("Family");
  await page.getByText("I have permission").check();
  await page.getByRole("button", {name:"Continue",exact:true}).click();
  const precision = page.getByLabel("Birth time", {exact:true});
  await precision.selectOption("unknown");
  await expect(page.getByRole("button", {name:"Calculate my reading"})).toBeDisabled();
  await precision.selectOption("hour");
  await expect(page.getByLabel("Minute (0–59)")).toBeHidden();
  await page.getByLabel("Hour (0–23)").selectOption("11");
  await page.getByLabel("Birth year").selectOption("1990");
  await page.getByLabel("Birth month").selectOption("6");
  await page.getByLabel("Birth day").selectOption("12");
  await page.getByLabel("Birth country or region").selectOption("CN");
  await page.getByRole("option", {name:"Beijing"}).click();
  await page.getByLabel("District (optional)").selectOption("cn-beijing-dongcheng");
  await page.getByRole("button", {name:"Calculate my reading"}).click();
  await expect(page.getByRole("heading",{name:"Your reading points to Metal"})).toBeVisible();
  await expect(page.locator("[data-reading-result] > section")).toHaveCount(10);
  const firstElement = page.locator(".reading-bars details").first();
  await expect(firstElement.locator("summary")).toHaveText(/^Metal/);
  await firstElement.locator("summary").click();
  await expect(firstElement.getByText(/Clarity and refinement/)).toBeVisible();
  await firstElement.locator("summary").click();
  await expect(firstElement.getByText(/Clarity and refinement/)).toBeHidden();
  await expect(page.getByText("Add your sex recorded at birth")).toBeVisible();
  await expect(page.getByText(code)).toBeVisible();
  expect(sent).toEqual({
    birth:{year:1990,month:6,day:12,time_precision:"hour",hour:11,minute:null,place_id:"cn-beijing-dongcheng",gender:null},
    subject:"other",name:"Sample Relative", relation:"Family",authorized:true,
  });
  expect(page.url()).toContain(`reading=${id}`);
  expect(page.url()).not.toContain("1990");
  expect(page.url()).not.toContain(code);
  await page.reload();
  await page.getByLabel("Guest reading code").fill(code);
  await page.getByRole("button", {name:"Open reading",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Your reading points to Metal"})).toBeVisible();
});

test("retry after a lost reading response reuses the original request key and payload", async ({page}) => {
  const submissions: Array<{key: string | undefined; body: string | null}> = [];
  await page.route("**/apps/orfate/v1/**", async route => {
    const request = route.request();
    const {pathname} = new URL(request.url());
    if (pathname.endsWith("/places")) {
      await route.fulfill({json:{places:[
        {id:"cn-beijing",label:"Beijing",country:"CN",district_available:false},
      ]}});
    } else if (pathname.endsWith("/readings") && request.method() === "POST") {
      submissions.push({key:request.headers()["idempotency-key"],body:request.postData()});
      if (submissions.length === 1) {
        await route.abort("connectionreset");
      } else {
        await route.fulfill({json:result});
      }
    } else {
      await route.fulfill({status:404,json:{error:{code:"not_found"}}});
    }
  });

  await page.goto("/pages/reading");
  await page.getByRole("button", {name:"Start my reading"}).click();
  await page.getByRole("button", {name:"Continue",exact:true}).click();
  await page.getByLabel("Birth year").selectOption("1990");
  await page.getByLabel("Birth month").selectOption("6");
  await page.getByLabel("Birth day").selectOption("12");
  await page.getByLabel("Birth time", {exact:true}).selectOption("hour");
  await page.getByLabel("Hour (0–23)").selectOption("11");
  await page.getByLabel("Birth country or region").selectOption("CN");
  await page.getByRole("option", {name:"Beijing"}).click();
  const calculate = page.getByRole("button", {name:"Calculate my reading"});
  await calculate.click();
  await expect(page.getByText("Your connection was interrupted.", {exact:false})).toBeVisible();
  await expect(calculate).toBeEnabled();
  await calculate.click();
  await expect(page.getByRole("heading", {name:"Your reading points to Metal"})).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`reading=${id}$`));

  expect(submissions).toHaveLength(2);
  expect(submissions[0]?.key).toBeTruthy();
  expect(submissions[0]?.body).toBeTruthy();
  expect(submissions[1]).toEqual(submissions[0]);
});

test("an account reading reopens after reload without sending a guest code", async ({page}) => {
  const owned = {reading_id:id, reading:result.reading, profile_id:"profile_test"};
  const readbacks: Array<string | undefined> = [];
  const entryUrls: string[] = [];
  page.on("request", request => {
    const url = new URL(request.url());
    if (url.pathname === "/assets/orfate.js") entryUrls.push(url.search);
  });
  await page.route(url => url.pathname === "/pages/reading" && url.searchParams.has("reading"), async route => {
    const response = await route.fetch();
    const html = await response.text();
    expect(html).toContain('src="/assets/orfate.js"');
    // Shopify's asset_url versions the entry script, while chunk imports use relative URLs.
    await route.fulfill({response, body:html.replace('src="/assets/orfate.js"', 'src="/assets/orfate.js?v=shopify-test"')});
  });
  await page.route("**/apps/orfate/v1/**", async route => {
    const request = route.request();
    const {pathname} = new URL(request.url());
    if (pathname.endsWith("/reading-relationships")) {
      await route.fulfill({json:{tags:[]}});
    } else if (pathname.endsWith(`/readings/${id}`) && request.method() === "GET") {
      readbacks.push(request.headers()["x-orfate-guest-code"]);
      await route.fulfill({json:owned});
    } else {
      await route.fulfill({status:404,json:{error:{code:"not_found"}}});
    }
  });

  const url = `/pages/reading?reading=${id}`;
  await page.goto(url);
  await expect(page.getByText("Saved to your account.")).toBeVisible();
  await expect(page.locator(".reading-code")).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", {name:"Your reading points to Metal"})).toBeVisible();
  await expect(page.getByText("Saved to your account.")).toBeVisible();
  expect(new URL(page.url()).search).toBe(`?reading=${id}`);
  expect(entryUrls).toEqual(["?v=shopify-test", "?v=shopify-test"]);
  expect(readbacks).toEqual([undefined,undefined]);
});

test("interpretation polls incrementally and replaces partial copy on fallback", async ({page}) => {
  await page.emulateMedia({reducedMotion:"reduce"});
  const requests: Array<[string | null, string | null]> = [];
  await page.route("**/apps/orfate/v1/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith("/text")) {
      requests.push([url.searchParams.get("after"), url.searchParams.get("generation")]);
      const content = requests.length === 1
        ? {text:"First draft", status:"writing", next_after:11, generation:1, reset:false}
        : {text:"Prepared general reading", status:"fallback", next_after:24, generation:2, reset:true};
      await route.fulfill({json:content});
    } else if (url.pathname.endsWith(id)) {
      await route.fulfill({json:result});
    } else {
      await route.fulfill({status:401,json:{error:{code:"login_required"}}});
    }
  });
  await page.goto(`/pages/reading?reading=${id}`);
  const content = page.locator(".reading-interpretation");
  await expect(content).toHaveText("First draft");
  await expect(content).toHaveClass(/reading-writing/);
  await expect(content).toHaveText("Prepared general reading");
  await expect(content).not.toHaveClass(/reading-writing/);
  expect(requests).toEqual([["0",null],["11","1"]]);
});
