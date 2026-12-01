import {expect, test} from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const initialPreferences = () => ({
  palette:"element", appearance:"system", view:"grid", grouped:true,
  notifications:{
    element_changes:{email:false,sms:false},
    new_pieces:{email:false,sms:false},
    promotions:{email:false,sms:false},
  },
});
const own = {id:"pr_self",self:true,name:"Avery",remark:null,subject_name:null,relation_tag:null,group_id:null,
  birthday:null,reading_id:"d4315e9e-f68d-424f-a109-c66b0cc33650",tiers:{earth:"yong"},
  current_until:null,recalc_remaining:3,reminder_birthday:false,reminder_change:false,
  chart:{pillars:["甲子","乙丑","丙寅","丁卯"]},lifetime:{earth:100}};
const peer = {id:"pr_peer",self:false,name:"Sam",remark:"Sam",subject_name:"Sam",relation_tag:"Friend",group_id:null as string | null,
  birthday:"0612",reading_id:"e8626521-5450-46bb-ad90-6c6918f9c0b8",tiers:{wood:"yong"},
  current_until:null,recalc_remaining:2,reminder_birthday:false,reminder_change:false};

test("mobile account home edits profiles, manages addresses and persists preferences", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  let person = {...peer};
  let eligible = true;
  const groups: {id:string;name:string;sort_order:number}[] = [];
  const saved: Record<string,unknown>[] = [];
  let preferences = initialPreferences();
  await page.route("**/apps/orfate/v1/**", route => {
    const path = new URL(route.request().url()).pathname.replace("/apps/orfate/v1","");
    const method = route.request().method();
    const json = () => route.request().postDataJSON();
    if (path === "/me") return route.fulfill({json:{complete:true}});
    if (path === "/profiles") return route.fulfill({json:{
      profiles:eligible ? [own,person] : [own], groups, limit:10,
      recycle_bin:eligible ? [] : [{id:person.id,name:person.name,restore_until:"2027-01-08T12:00:00Z"}],
    }});
    if (path === "/profiles/groups") {
      const group = {id:"GROUP-A",name:json().name,sort_order:0};
      groups.push(group);
      return route.fulfill({json:group});
    }
    if (path === "/profiles/pr_peer") {
      if (method === "DELETE") {
        eligible = false;
        return route.fulfill({json:{restore_until:"2027-01-08T12:00:00Z"}});
      }
      const patch = json();
      person = {...person,...patch,name:patch.remark ?? person.name};
      return route.fulfill({json:person});
    }
    if (path === "/profiles/pr_peer/restore") {
      eligible = true;
      return route.fulfill({json:person});
    }
    if (path === "/profiles/pr_peer/addresses") {
      if (method === "GET") return route.fulfill({json:{addresses:saved,limit:5}});
      const item = {...json(),id:"ADDRESS-A",is_default:true};
      saved.push(item);
      return route.fulfill({json:item});
    }
    if (path === "/preferences") {
      if (method === "PATCH") preferences = {...preferences,...json()};
      return route.fulfill({json:preferences});
    }
    return route.fallback();
  });

  await page.goto("/pages/my-home");
  await expect(page.locator("body")).toHaveAttribute("data-theme-scope", "context");
  await expect(page.getByRole("heading",{name:"Avery"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Four pillars"})).toBeVisible();
  await expect(page.getByText("Birth date · ••••–06–12")).toBeVisible();
  const ownCard = page.locator("article").filter({has:page.getByRole("heading",{name:"Avery",exact:true})});
  await expect(ownCard.getByRole("link",{name:"View reading"})).toHaveAttribute("href", new URL(`/pages/reading?reading=${own.reading_id}`, page.url()).href);
  await expect(ownCard.getByRole("button",{name:"Delete profile"})).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  const results = await new AxeBuilder({page}).analyze();
  expect(results.violations).toEqual([]);

  await page.getByRole("button",{name:"Organize",exact:true}).click();
  const organizer = page.getByRole("dialog",{name:"Organize groups"});
  await organizer.getByLabel("New group name").fill("Family");
  await organizer.getByRole("button",{name:"Add group"}).click();
  await expect(organizer.getByText("Group added.")).toBeVisible();
  await organizer.getByRole("button",{name:"Close groups"}).click();

  const friendCard = page.locator("article").filter({has:page.getByRole("heading",{name:"Sam",exact:true})});
  await friendCard.getByRole("button",{name:"Edit profile"}).click();
  const editor = page.getByRole("dialog",{name:"Edit profile"});
  await editor.getByLabel("My name for them").fill("My cousin");
  await editor.getByLabel("Group",{exact:true}).selectOption("GROUP-A");
  await editor.getByRole("button",{name:"Save profile"}).click();
  const edited = page.locator("article").filter({has:page.getByRole("heading",{name:"My cousin",exact:true})});
  await expect(page.getByText("Family (1)")).toBeVisible();
  await expect(edited.getByText("Sam",{exact:true})).toBeVisible();
  await edited.getByLabel("Birthday reminder").check();
  await expect(page.getByText("Reminder preference saved.")).toBeVisible();

  await edited.getByRole("button",{name:"Shipping addresses"}).click();
  const ships = page.getByRole("dialog",{name:"Shipping addresses"});
  await ships.getByRole("button",{name:"Add an address"}).click();
  await ships.getByLabel("Label",{exact:true}).fill("Home");
  await ships.getByLabel("Recipient").fill("Fixture Recipient");
  await ships.getByLabel("Street address").fill("742 Fixture Street");
  await ships.getByLabel("City",{exact:true}).fill("New York");
  await ships.getByLabel("ZIP or postal code").fill("10001");
  await ships.getByRole("button",{name:"Save address"}).click();
  await expect(ships.getByRole("heading",{name:"Home · Default"})).toBeVisible();
  await ships.getByRole("button",{name:"Close addresses"}).click();
  await expect(page).toHaveURL(/\/pages\/my-home$/);

  await edited.getByRole("button",{name:"Delete profile"}).click();
  await page.getByRole("dialog",{name:"Confirm removal"}).getByRole("button",{name:"Remove",exact:true}).click();
  await expect(edited).toHaveCount(0);
  await page.getByRole("button",{name:"Restore My cousin"}).click();
  await expect(edited).toBeVisible();
  await page.getByRole("button",{name:"Notifications",exact:true}).click();
  await page.getByRole("group",{name:"New pieces for you"}).getByLabel("Email").check();
  await page.getByRole("button",{name:"Save notification preferences"}).click();
  await expect(page.getByText("Preferences saved.")).toBeVisible();
  await page.getByRole("button",{name:"Display",exact:true}).click();
  await page.locator("[data-display-form]").getByLabel("Appearance",{exact:true}).selectOption("dark");
  await page.getByLabel("Product listing view").selectOption("list");
  await page.getByRole("button",{name:"Save display preferences"}).click();
  await expect(page.locator("body")).toHaveClass(/\bdm\b/);
  expect(preferences.notifications.new_pieces.email).toBe(true);
  expect(preferences.view).toBe("list");
});

test("an incomplete account is taken to onboarding and returns to its home after saving", async ({page}) => {
  let complete = false;
  await page.route("**/apps/orfate/v1/me", route => {
    if (route.request().method() === "PATCH") complete = true;
    return route.fulfill({json:{complete,display_name:complete ? "Avery" : null,handle:complete ? "avery" : null,
      remaining_changes:{display_name:3,handle:3}}});
  });
  await page.route("**/apps/orfate/v1/profiles", route =>
    route.fulfill({json:{profiles:[],groups:[],recycle_bin:[],limit:10}}));
  await page.route("**/apps/orfate/v1/preferences", route => route.fulfill({json:initialPreferences()}));
  await page.goto("/pages/my-home");
  await expect(page).toHaveURL(/\/pages\/account-details\?return_to=/);
  const form = page.getByRole("dialog",{name:"Complete your profile"});
  await form.getByLabel("Display name").fill("Avery");
  await form.getByLabel("Custom ID").fill("avery");
  await form.getByRole("button",{name:"Save details"}).click();
  await expect(page).toHaveURL(/\/pages\/my-home$/);
  await expect(page.getByRole("heading",{name:"My profile"})).toBeVisible();
});
