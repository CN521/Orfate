import {storePath, t} from "../language";
import {loginReturnUrl, request, StorefrontError} from "../api";
import {money, remember} from "./catalog-context";
import {add, busy, button, link, message, mutations} from "./home-controls";
import {bagToken, mutateBag, readBag} from "./bag-client";
import type {Bag, BagItem, Favorites, Recipient, SavedItem} from "./bag-client";

type Group<T> = {heading:string;items:T[]};

function groupedItems<T extends SavedItem>(items: T[], recipients: Recipient[]) {
  const groups = new Map<string,Group<T>>();
  for (const item of items) {
    const key = item.recipient_unavailable ? "unavailable" : item.profile_id ?? "";
    const recipient = recipients.find(person => person.id === item.profile_id);
    if (!groups.has(key)) {
      const heading = item.recipient_unavailable ? t("Recipient needs updating")
        : recipient?.self ? t("For me") : recipient ? t("For {0}", recipient.name) : t("No recipient");
      groups.set(key,{heading,items:[]});
    }
    groups.get(key)!.items.push(item);
  }
  return groups.values();
}

function recipientSelect(recipients: Recipient[], current: string | null) {
  const select = document.createElement("select");
  select.append(new Option(t("No recipient"),""));
  const groups = new Map<string,HTMLOptGroupElement>();
  for (const person of recipients) {
    const option = new Option(person.self ? t("For me") : person.name,person.id);
    const name = person.group;
    if (name && !person.self) {
      let group = groups.get(name);
      if (!group) {
        group = document.createElement("optgroup");
        group.label = name;
        groups.set(name,group);
        select.append(group);
      }
      group.append(option);
    } else select.append(option);
  }
  select.value = current ?? "";
  return select;
}

function showItem(parent: HTMLElement, root: HTMLElement, item: SavedItem, known: Recipient[]) {
  const row = add(parent,"article","","bag-line");
  const info = add(row,"div","","bag-line-info");
  if (item.image) {
    const image = add(info,"img");
    image.src = item.image;
    image.alt = "";
    image.loading = "lazy";
    image.width = 64;
    image.height = 80;
  }
  const caption = add(info,"div");
  const title = add(caption,root.hasAttribute("data-bag-drawer") ? "h4" : "h3",undefined,"bag-line-title");
  if (item.handle) {
    const anchor = link(title,item.title,storePath(`/products/${encodeURIComponent(item.handle)}`));
    anchor.dataset.bagControl = "title";
    anchor.onclick = () => {
      const recipient = known.find(person => person.id === item.profile_id);
      remember(recipient
        ? {mode:recipient.self ? "self" : "other",profile:recipient.id,period:"current"}
        : {mode:"all_attributed",period:"lifetime"});
    };
  } else title.textContent = item.title;
  return {row,caption};
}

function isOpenSurface(root: HTMLElement) {
  return !(root instanceof HTMLDialogElement) || root.open;
}

function focusWasLost(root: HTMLElement) {
  const active = document.activeElement;
  return !active || active === document.body || active === document.documentElement || active === root;
}

function announceBagUpdate(root: HTMLElement, status: HTMLElement, text: string, startedInside: boolean) {
  if (!isOpenSurface(root)) return;
  const live = root.querySelector<HTMLElement>("[data-bag-live]");
  if (startedInside && focusWasLost(root)) {
    if (text) status.textContent = text;
    if (live) live.textContent = "";
    status.tabIndex = -1;
    status.focus();
  } else if (text) {
    status.textContent = text;
    if (live) {
      live.textContent = "";
      window.setTimeout(() => {
        if (isOpenSurface(root)) live.textContent = text;
      }, 120);
    }
  }
}

function recipientEditor(root: HTMLElement, row: HTMLElement, item: SavedItem, people: Recipient[], status: HTMLElement, change: (profile: string | null, units?: number) => Promise<void>, announcement: string, quantity = 1) {
  if (!people.length && !item.recipient_unavailable) return;
  const editor = add(row,"details","","bag-recipient-edit");
  const summary = add(editor,"summary",t("Change recipient"));
  summary.dataset.bagControl = "recipient-summary";
  const form = add(editor,"form","","bag-edit-form");
  const label = add(form,"label",t("Recipient"));
  const select = recipientSelect(people,item.profile_id);
  select.dataset.bagControl = "recipient-select";
  label.append(select);
  let units: HTMLInputElement | undefined;
  if (quantity > 1) {
    const amount = add(form,"label",t("Quantity to move"));
    units = add(amount,"input");
    units.type = "number";
    units.min = "1";
    units.max = String(quantity);
    units.step = "1";
    units.value = String(quantity);
    units.required = true;
    units.dataset.bagControl = "recipient-units";
  }
  const save = add(form,"button",t("Save recipient"),"btn btn-outline");
  save.type = "submit";
  save.dataset.bagControl = "recipient-save";
  form.onsubmit = event => {
    event.preventDefault();
    const startedInside = root.contains(document.activeElement);
    void busy(save,status,async () => {
      await change(select.value || null,units ? Number(units.value) : undefined);
      announceBagUpdate(root,status,announcement,startedInside);
    });
  };
}

function drawBag(root: HTMLElement, bag: Bag) {
  const items = root.querySelector<HTMLElement>("[data-bag-items]")!;
  const status = root.querySelector<HTMLElement>("[data-bag-status]")!;
  const summary = root.querySelector<HTMLElement>("[data-bag-summary]")!;
  const active = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const hadItemFocus = Boolean(isOpenSurface(root) && active && items.contains(active));
  const focusedItemId = hadItemFocus ? active?.closest<HTMLElement>("[data-bag-item-id]")?.dataset.bagItemId : undefined;
  const focusedControl = hadItemFocus ? active?.dataset.bagControl : undefined;
  items.replaceChildren();
  summary.replaceChildren();
  status.textContent = bag.count ? "" : t("Your bag is empty.");
  for (const group of groupedItems(bag.items,bag.recipients)) {
    const section = add(items,"section","","bag-group");
    add(section,root.hasAttribute("data-bag-drawer") ? "h3" : "h2",group.heading,"t-h3");
    for (const item of group.items) drawBagItem(section,root,item,status,bag);
  }
  for (const total of bag.totals) {
    const formatted = money(total.amount_minor,total.currency);
    if (formatted) {
      const line = add(summary,"p");
      add(line,"span",t("Subtotal"));
      add(line,"strong",formatted);
    }
  }
  summary.hidden = !summary.childElementCount;
  const checkout = root.querySelector<HTMLElement>("[data-bag-checkout]");
  if (checkout) checkout.hidden = !bag.count;
  if (hadItemFocus) {
    const sameRow = focusedItemId
      ? [...items.querySelectorAll<HTMLElement>("[data-bag-item-id]")].find(node => node.dataset.bagItemId === focusedItemId)
      : undefined;
    const sameControl = sameRow && focusedControl
      ? [...sameRow.querySelectorAll<HTMLElement>("[data-bag-control]")].find(node => node.dataset.bagControl === focusedControl)
      : undefined;
    const target = sameControl
      ?? sameRow?.querySelector<HTMLElement>("input[type=number],a,button")
      ?? items.querySelector<HTMLElement>("a,button,input")
      ?? root.querySelector<HTMLElement>("button[aria-label],a[href]");
    target?.focus();
  }
}

function drawBagItem(section: HTMLElement, root: HTMLElement, item: BagItem, status: HTMLElement, bag: Bag) {
  const {row,caption} = showItem(section,root,item,bag.recipients);
  row.dataset.bagItemId = item.id;
  if (item.variant_title && item.variant_title !== "Default Title") add(caption,"p",item.variant_title);
  const price = money(item.quantity * item.price_minor,item.currency);
  if (price) add(caption,"p",price);
  if (!item.available) add(caption,"p",t("Currently unavailable."));
  const form = add(row,"form","","bag-edit-form bag-quantity");
  const label = add(form,"label",t("Quantity"));
  const amount = add(label,"input");
  amount.type = "number";
  amount.min = "1";
  amount.max = "2147483647";
  amount.step = "1";
  amount.value = String(item.quantity);
  amount.required = true;
  amount.dataset.bagControl = "quantity";
  const update = add(form,"button",t("Update quantity"),"btn btn-outline");
  update.type = "submit";
  update.dataset.bagControl = "update";
  form.onsubmit = event => {
    event.preventDefault();
    const quantity = Number(amount.value);
    if (quantity === item.quantity) return;
    const startedInside = root.contains(document.activeElement);
    void busy(update,status,async () => {
      await mutateBag("PATCH",{id:item.id,quantity});
      announceBagUpdate(root,status,t("Quantity updated."),startedInside);
    });
  };
  recipientEditor(root,row,item,bag.recipients,status,async (profile,units) => {
    await mutateBag("PATCH",{id:item.id,profile_id:profile,...(units ? {move_quantity:units} : {})});
  },t("Recipient updated."),item.quantity);
  const remove = button(row,t("Remove"),() => {
    const startedInside = root.contains(document.activeElement);
    void busy(remove,status,async () => {
      const next = await mutateBag("DELETE",{id:item.id});
      announceBagUpdate(root,status,next.count ? t("Item removed from bag.") : "",startedInside);
    });
  });
  remove.dataset.bagControl = "remove";
  remove.setAttribute("aria-label",t("Remove {0} from bag", item.title));
}

function initFavorites(root: HTMLElement) {
  const items = root.querySelector<HTMLElement>("[data-bag-items]")!;
  const status = root.querySelector<HTMLElement>("[data-bag-status]")!;
  const mutate = mutations();

  function draw(data: Favorites) {
    items.replaceChildren();
    status.textContent = data.items.length ? "" : t("You haven’t saved any pieces yet.");
    for (const group of groupedItems(data.items,data.recipients)) {
      const section = add(items,"section","","bag-group");
      add(section,"h2",group.heading,"t-h3");
      for (const item of group.items) {
        const {row,caption} = showItem(section,root,item,data.recipients);
        if (!item.handle) add(caption,"p",t("Currently unavailable."));
        recipientEditor(root,row,item,data.recipients,status,async profile => {
          draw(await mutate<Favorites>("PATCH","/wishlist",{id:item.id,profile_id:profile}));
        },t("Recipient updated."));
        const remove = button(row,t("Remove"),() => void busy(remove,status,async () => {
          draw(await mutate<Favorites>("DELETE","/wishlist",{id:item.id}));
        }));
        remove.setAttribute("aria-label",t("Remove {0} from favorites", item.title));
      }
    }
  }

  function load() {
    items.replaceChildren();
    status.textContent = t("Loading your favorites…");
    void request<Favorites>("/wishlist",{redirectOnLogin:false}).then(draw).catch(error => {
      status.textContent = message(error);
      if (error instanceof StorefrontError && error.code === "login_required") {
        const login = loginReturnUrl(document.body.dataset.loginUrl ?? "",new URL(location.href));
        if (login) link(items,t("Sign in"),login,"btn");
      } else button(items,t("Try again"),load);
    });
  }
  load();
}

export function initShoppingBag(pendingTrigger: HTMLElement | null = null) {
  const drawer = document.querySelector<HTMLDialogElement>("[data-bag-drawer]");
  const page = document.querySelector<HTMLElement>("[data-bag-page]");
  const triggers = [...document.querySelectorAll<HTMLAnchorElement>("[data-open-bag]")];
  const surfaces = [drawer,page].filter((root): root is HTMLElement => root !== null);
  let revision = 0;
  let opener: HTMLElement | null = null;

  function render(bag: Bag) {
    revision++;
    for (const trigger of triggers) {
      const badge = trigger.querySelector<HTMLElement>("[data-bag-count]");
      if (badge) {
        badge.hidden = false;
        badge.dataset.bagCount = String(bag.count);
        badge.textContent = "";
      }
      trigger.setAttribute("aria-label",t("Shopping bag, {0} {1}", bag.count, bag.count === 1 ? "item" : "items"));
    }
    for (const root of surfaces) drawBag(root,bag);
  }

  async function load() {
    const generation = ++revision;
    try {
      const bag = await readBag();
      if (generation === revision) render(bag);
    } catch (error) {
      if (generation !== revision) return;
      for (const root of surfaces) {
        const status = root.querySelector<HTMLElement>("[data-bag-status]")!;
        status.textContent = message(error) + " ";
        button(status,t("Try again"),() => void load());
      }
    }
  }

  function open(trigger: HTMLElement | null, reload: boolean) {
    if (!drawer) return;
    if (!drawer.open) {
      opener = trigger;
      drawer.showModal();
    }
    if (reload) void load();
  }

  for (const trigger of triggers) {
    trigger.addEventListener("click",event => {
      if (!drawer || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      open(trigger,true);
    });
  }
  drawer?.addEventListener("close",() => opener?.focus());
  window.addEventListener("orfate:bag-change",event => {
    if (event instanceof CustomEvent) render(event.detail as Bag);
  });
  window.addEventListener("orfate:open-bag",event => {
    open(event instanceof CustomEvent && event.detail instanceof HTMLElement ? event.detail : null,false);
  });
  window.addEventListener("storage",event => {
    if (event.key === "orfate.guest-bag.v1") void load();
  });
  if (drawer) drawer.dataset.bagReady = "true";
  if (pendingTrigger) open(pendingTrigger,true);
  else if (page || bagToken() || document.body.hasAttribute("data-signed-shopify-customer")) void load();
  const favorites = document.querySelector<HTMLElement>("[data-wishlist-page]");
  if (favorites) initFavorites(favorites);
}
