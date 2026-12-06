import {storePath, t} from "../language";
import {request, StorefrontError} from "../api";
import {listingView, setThemeElement} from "../appearance";
import {
  attachEntry, batch, context, elementLabel, label, markerLabel, matched, money, people,
  personQuery, preparePeople, remember,
} from "./catalog-context";
import type {Card, CatalogItem, Context, Listing, Mode, Person} from "./catalog-context";
import {paginate, pageShape} from "./catalog-pages";
import type {Block} from "./catalog-pages";

type Order = "system" | "price_asc" | "price_desc" | "sales_desc";
const orderLabels: Record<Order, string> = {
  system:t("Price"), price_asc:t("Price ↑"), price_desc:t("Price ↓"), sales_desc:t("Price"),
};
const priceOrder: Record<Order, Order> = {
  system:"price_asc", price_asc:"price_desc", price_desc:"system", sales_desc:"price_asc",
};

function choice(group: HTMLElement, name: string, value: string) {
  const wrapper = document.createElement("label");
  const input = document.createElement("input");
  input.type = "checkbox";
  input.name = name;
  input.value = value;
  wrapper.append(input, document.createTextNode(label(value)));
  group.append(wrapper);
}

function productCard(item: CatalogItem, details: Card, unmatched: boolean, recipient: Context) {
  const article = document.createElement("article");
  article.className = "product-card";
  article.dataset.productCode = item.code;
  const link = document.createElement("a");
  link.href = storePath(`/products/${encodeURIComponent(details.handle)}`);
  link.className = "product-card-link";
  attachEntry(link, item.code, unmatched);
  link.addEventListener("click", () => remember(recipient));
  const frame = document.createElement("div");
  frame.className = "product-image catalog-card-image";
  for (const source of details.images) {
    const image = document.createElement("img");
    image.src = source;
    image.loading = "lazy";
    image.alt = "";
    frame.append(image);
  }
  const wish = document.createElement("span");
  wish.className = "card-wish-btn";
  wish.setAttribute("aria-hidden", "true");
  wish.textContent = "♡";
  frame.append(wish);
  link.append(frame);
  const title = document.createElement("h3");
  title.textContent = details.title;
  link.append(title);
  const slot = (className: string, text: string) => {
    const line = document.createElement("p");
    line.className = className;
    line.textContent = text;
    if (text) line.title = text;
    return line;
  };
  const price = slot("product-price", money(details.price_minor, details.currency));
  const material = slot("product-material", details.materials?.map(label).join(" · ") ?? "");
  const offer = details.promotion;
  const promotion = slot("product-promotion", offer ? [offer.title, offer.condition].filter(Boolean).join(" · ") : "");
  const stock = slot("product-stock", !details.in_stock ? t("Sold out") : details.has_unavailable_variant ? t("Some options are sold out") : "");
  const attrs = document.createElement("div");
  attrs.className = "piece-attributes";
  elementLabel(attrs, item.attributes);
  const attributeSlot = document.createElement("div");
  attributeSlot.className = "product-attributes-slot";
  attributeSlot.append(attrs);
  const marker = document.createElement("p");
  marker.className = "piece-marker";
  marker.textContent = markerLabel(item.recommendation);
  marker.hidden = !marker.textContent;
  article.append(link, attributeSlot, material, price, promotion, stock, marker);
  return article;
}

const blocksFor = (result: Listing, expanded: boolean): Block[] => {
  if (result.sections.pieces) return [{key:"pieces", items:result.sections.pieces}];
  const blocks: Block[] = [
    {key:"recommended", items:result.sections.recommended ?? []},
    {key:"attributeless", title:t("Pieces without an element"), items:result.sections.attributeless ?? []},
  ];
  if (result.sections.unmatched?.length) {
    blocks.push({key:"unmatched", disclosure:true, items:expanded ? result.sections.unmatched : []});
  }
  return blocks;
};

export async function initCollection() {
  const section = document.querySelector<HTMLElement>("[data-catalog][data-overall]");
  if (!section) return;
  const host = section;
  const controls = host.querySelector<HTMLElement>("[data-catalog-controls]")!;
  const output = host.querySelector<HTMLElement>("[data-catalog-results]")!;
  const fallback = host.querySelector<HTMLElement>("[data-catalog-native]")!;
  const storefrontTitles = new Map<string, string>();
  for (const card of fallback.querySelectorAll<HTMLElement>("[data-product-code]")) {
    const code = card.dataset.productCode;
    const title = card.querySelector("h3")?.textContent?.trim();
    if (code && title) storefrontTitles.set(code, title);
  }
  const status = host.querySelector<HTMLElement>("[data-catalog-status]")!;
  const chips = host.querySelector<HTMLElement>("[data-catalog-chips]")!;
  const pageNav = host.querySelector<HTMLElement>("[data-catalog-pages]")!;
  const period = host.querySelector<HTMLElement>("[data-period]")!;
  const drawer = host.querySelector<HTMLDialogElement>("[data-catalog-options]")!;
  const peopleDialog = host.querySelector<HTMLDialogElement>("[data-shopping-people]")!;
  const form = drawer.querySelector<HTMLFormElement>(".catalog-filters")!;
  drawer.querySelector<HTMLButtonElement>("[data-close]")!.onclick = () => drawer.close();
  const price = form.querySelector<HTMLButtonElement>("[data-price-order]")!;
  const orderButtons = [...form.querySelectorAll<HTMLButtonElement>("[data-sort]")];
  const groups = [...form.querySelectorAll<HTMLElement>("[data-facets]")];
  const inlineBar = controls.querySelector<HTMLElement>("[data-inline-filters]");
  const inlineFacets = [...(inlineBar?.querySelectorAll<HTMLSelectElement>("[data-inline-facet]") ?? [])];
  const inlinePrices = [...(inlineBar?.querySelectorAll<HTMLInputElement>("[data-inline-price]") ?? [])];
  const inlineToggles = [...(inlineBar?.querySelectorAll<HTMLButtonElement>("[data-inline-toggle]") ?? [])];
  const inlineElements = [...(inlineBar?.querySelectorAll<HTMLButtonElement>("[data-inline-el]") ?? [])];
  const inlineSorts = [...(inlineBar?.querySelectorAll<HTMLButtonElement>("[data-inline-sort]") ?? [])];
  const inlinePriceOrder = inlineBar?.querySelector<HTMLButtonElement>("[data-inline-price-order]") ?? null;
  const inlineViews = [...(inlineBar?.querySelectorAll<HTMLButtonElement>("[data-inline-view]") ?? [])];
  const modeButtons = [...controls.querySelectorAll<HTMLButtonElement>("[data-mode]")];
  const periodButtons = [...period.querySelectorAll<HTMLButtonElement>("[data-value]")];
  const knownPeople = await people().catch((): Person[] => []);
  const self = knownPeople.find(person => person.self);
  const saved = context();
  const pending = saved?.profile ? knownPeople.find(person => person.id === saved.profile) : null;
  let current: Context = pending
    ? {...saved!, mode:pending.self ? "self" : "other"}
    : saved && (saved.mode === "all_attributed" || saved.mode === "all_attributeless")
      ? saved : {mode:self ? "self" : "all_attributed", period:self?.current_available ? "current" : "lifetime"};
  let result: Listing | null = null;
  let resultContext = current;
  let page = 0;
  let expanded = false;
  let list = listingView() === "list";
  let sort: Order = "system";
  let listingRequest: AbortController | undefined;
  let cardRequest: AbortController | undefined;
  const cardCache = new Map<string, Card>();
  let activeFilters = new URLSearchParams();
  let facetKey = "";

  function goToTop() {
    controls.scrollIntoView({block:"start"});
    controls.querySelector<HTMLButtonElement>(`[data-mode="${current.mode}"]`)?.focus({preventScroll:true});
  }

  async function render(focus = false, enterUnmatched = false) {
    if (!result) return;
    const recipient = resultContext;
    cardRequest?.abort();
    const controller = new AbortController();
    cardRequest = controller;
    const {columns, rows} = pageShape(window.innerWidth, list);
    const pages = paginate(blocksFor(result, expanded), columns, rows);
    page = Math.min(page, pages.length - 1);
    const parts = pages[page] ?? [];
    const codes = parts.flatMap(part => part.items.map(item => item.code)).filter(code => !cardCache.has(code));
    try {
      const result = await batch<{cards: Record<string, Card>}>("/products/cards", codes, controller.signal);
      if (controller.signal.aborted) return;
      for (const entry of result) for (const [code, card] of Object.entries(entry.cards)) cardCache.set(code, card);
    } catch {
      if (!controller.signal.aborted) status.textContent = t("Some pieces are temporarily unavailable.");
      return;
    }
    const content = document.createDocumentFragment();
    for (const part of parts) {
      if (part.title) {
        const heading = document.createElement("h2");
        heading.className = "catalog-divider";
        heading.textContent = part.title;
        content.append(heading);
      }
      if (part.disclosure) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "catalog-divider btn btn-outline catalog-disclosure-btn";
        button.setAttribute("aria-expanded", String(expanded));
        button.textContent = expanded ? t("Hide other pieces") : t("Browse other pieces");
        button.onclick = async () => {
          if (button.hasAttribute("aria-busy")) return;
          button.setAttribute("aria-busy", "true");
          const closing = expanded;
          const pieces = button.nextElementSibling;
          if (closing && pieces?.hasAttribute("data-unmatched-pieces") && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
            await pieces.animate([{opacity:1}, {opacity:0,transform:"translateY(6px)"}], {duration:220,easing:"ease-out"}).finished.catch(() => undefined);
          }
          if (!button.isConnected) return;
          expanded = !closing;
          await render(false, !closing);
          button.removeAttribute("aria-busy");
          output.querySelector<HTMLElement>("button[aria-expanded]")?.focus({preventScroll:true});
        };
        content.append(button);
      }
      if (!part.items.length) continue;
      const grid = document.createElement("div");
      grid.className = list ? "catalog-list" : "product-grid";
      if (part.key === "unmatched") {
        grid.setAttribute("data-unmatched-pieces", "");
        grid.classList.toggle("catalog-disclosure-enter", enterUnmatched);
      }
      for (const item of part.items) {
        const detail = cardCache.get(item.code);
        if (detail) {
          const title = storefrontTitles.get(item.code) ?? detail.title;
          grid.append(productCard(item, {...detail, title}, part.key === "unmatched", recipient));
        }
      }
      content.append(grid);
    }
    output.replaceChildren(content);
    pageNav.replaceChildren();
    if (pages.length > 1) {
      const move = (text: string, offset: number, disabled: boolean) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "btn btn-outline";
        button.disabled = disabled;
        button.textContent = text;
        button.onclick = () => {page += offset; void render(true);};
        pageNav.append(button);
      };
      move(t("Previous"), -1, page === 0);
      const count = document.createElement("span");
      count.textContent = t("Page {0} of {1}", page + 1, pages.length);
      pageNav.append(count);
      move(t("Next"), 1, page === pages.length - 1);
    }
    if (focus) goToTop();
  }

  function syncFacets(facets: Listing["filters"]) {
    const available = JSON.stringify(facets);
    if (facetKey !== available) {
      for (const group of groups) {
        const key = group.dataset.facets as keyof Listing["filters"];
        const legend = group.querySelector("legend")!;
        group.replaceChildren(legend);
        for (const value of facets[key]) choice(group, key, value);
        group.hidden = !facets[key].length || (key === "categories" && host.dataset.overall !== "true");
      }
      for (const select of inlineFacets) {
        const key = select.dataset.inlineFacet as keyof Listing["filters"];
        const placeholder = select.options[0]?.textContent ?? "";
        select.replaceChildren(new Option(placeholder, ""));
        for (const value of facets[key] ?? []) select.append(new Option(label(value), value));
      }
      facetKey = available;
    }
    form.querySelector<HTMLElement>("[data-elements]")!.hidden = current.mode === "all_attributeless";
    const elGroup = inlineBar?.querySelector<HTMLElement>(".fbar-elements");
    if (elGroup) elGroup.hidden = current.mode === "all_attributeless";
    for (const select of inlineFacets) {
      const key = select.dataset.inlineFacet ?? "";
      select.value = activeFilters.get(key) ?? "";
    }
    for (const input of inlinePrices) {
      const key = input.dataset.inlinePrice ?? "";
      input.value = activeFilters.has(key) ? String(Number(activeFilters.get(key)) / 100) : "";
    }
    for (const btn of inlineToggles) {
      btn.setAttribute("aria-pressed", String(activeFilters.has(btn.dataset.inlineToggle ?? "")));
    }
    for (const btn of inlineElements) {
      btn.setAttribute("aria-pressed", String(activeFilters.getAll("attributes").includes(btn.dataset.inlineEl ?? "")));
    }
    if (!drawer.open) {
      for (const input of form.querySelectorAll<HTMLInputElement>("input")) {
        if (input.type === "checkbox") input.checked = activeFilters.getAll(input.name).includes(input.value);
        else if (input.name) input.value = activeFilters.has(input.name) ? String(Number(activeFilters.get(input.name)) / 100) : "";
      }
    }
    chips.replaceChildren();
    for (const [key, value] of activeFilters) {
      const chip = document.createElement("button");
      chip.className = "btn btn-outline";
      chip.type = "button";
      const descriptions: Record<string, string> = {
        price_min:t("From {0}", Number(value) / 100), price_max:t("Up to {0}", Number(value) / 100),
        in_stock:t("In stock"), on_sale:t("On offer"),
      };
      const title = descriptions[key] ?? label(value);
      chip.textContent = `${title} ×`;
      chip.setAttribute("aria-label", t("Remove {0} filter", title));
      chip.onclick = () => {activeFilters.delete(key, value); void refresh();};
      chips.append(chip);
    }
    if (activeFilters.size) {
      const clear = document.createElement("button");
      clear.type = "button";
      clear.className = "text-link";
      clear.textContent = t("Clear all");
      clear.onclick = () => {activeFilters = new URLSearchParams(); void refresh();};
      chips.append(clear);
    }
  }

  async function refresh() {
    listingRequest?.abort();
    cardRequest?.abort();
    const controller = new AbortController();
    listingRequest = controller;
    page = 0;
    if (!result) host.setAttribute("data-catalog-loading", "");
    status.textContent = t("Loading pieces…");
    const query = personQuery(current);
    query.set("sort", sort);
    if (host.dataset.category) query.set("category", host.dataset.category);
    for (const [key, value] of activeFilters) query.append(key, value);
    try {
      const reply = await request<Listing>(`/listing?${query}`, {redirectOnLogin:false, signal:controller.signal});
      if (controller.signal.aborted) return;
      host.removeAttribute("data-catalog-loading");
      result = reply;
      current.period = reply.period;
      resultContext = {...current};
      remember(current);
      controls.hidden = false;
      fallback.hidden = true;
      output.hidden = false;
      const hasPrimary = Boolean(
        reply.sections.pieces?.length ||
        reply.sections.recommended?.length ||
        reply.sections.attributeless?.length,
      );
      const hasUnmatchedOnly = matched(current.mode) && reply.reading_available && !hasPrimary && Boolean(reply.sections.unmatched?.length);
      status.textContent = reply.no_recommendation
        ? t("This birth-time range is too broad for reliable recommendations. You can still explore pieces without an element.")
        : matched(current.mode) && !reply.reading_available
          ? t("Create a reading to see pieces for you.")
          : hasUnmatchedOnly
            ? t("No pieces in the current catalog match this reading yet. You can browse other pieces below or view all five-element pieces.")
            : Object.values(reply.sections).some(items => items.length) ? "" : t("No pieces match these filters.");
      const readingLink = controls.querySelector<HTMLElement>("[data-catalog-reading]");
      if (readingLink) readingLink.hidden = !matched(current.mode) || reply.reading_available;
      const countEl = host.querySelector<HTMLElement>("[data-collection-count]");
      if (countEl) {
        const visibleCount = Object.values(reply.sections).reduce((sum, items) => sum + items.length, 0);
        countEl.textContent = String(visibleCount);
      }
      for (const button of modeButtons) button.setAttribute("aria-pressed", String(button.dataset.mode === current.mode));
      period.hidden = !matched(current.mode) || !reply.reading_available;
      for (const button of periodButtons) {
        button.disabled = button.dataset.value === "current" && !reply.current_available;
        button.setAttribute("aria-pressed", String(button.dataset.value === current.period));
      }
      period.querySelector<HTMLElement>("[data-period-note]")!.hidden = reply.current_available;
      price.textContent = orderLabels[sort];
      price.setAttribute("aria-pressed", String(sort.startsWith("price")));
      for (const button of orderButtons) button.setAttribute("aria-pressed", String(button.dataset.sort === sort));
      if (inlinePriceOrder) {
        inlinePriceOrder.textContent = orderLabels[sort];
        inlinePriceOrder.setAttribute("aria-pressed", String(sort.startsWith("price")));
      }
      for (const button of inlineSorts) button.setAttribute("aria-pressed", String(button.dataset.inlineSort === sort));
      syncFacets(reply.filters);
      setThemeElement(reply.element);
      await render();
    } catch (error) {
      if (controller.signal.aborted) return;
      host.removeAttribute("data-catalog-loading");
      status.textContent = result
        ? error instanceof StorefrontError ? error.message : t("Pieces are temporarily unavailable.")
        : "";
    }
  }

  function changeMode(mode: Mode, person?: Person) {
    if (mode === current.mode && person?.id === current.profile) return;
    expanded = false;
    current = {mode, profile:person?.id, period:person?.current_available ? "current" : "lifetime"};
    if (mode === "all_attributeless") activeFilters.delete("attributes");
    void refresh();
  }

  preparePeople(peopleDialog, knownPeople, person => changeMode("other", person), false);
  for (const button of modeButtons) button.onclick = () => {
    const mode = button.dataset.mode as Mode;
    if (mode === "other") peopleDialog.showModal();
    else changeMode(mode, mode === "self" ? self : undefined);
  };
  for (const button of periodButtons) button.onclick = () => {
    current.period = button.dataset.value === "current" ? "current" : "lifetime";
    void refresh();
  };
  for (const button of orderButtons) button.onclick = () => {
    sort = button.dataset.sort === "sales_desc" ? "sales_desc" : "system";
    void refresh();
  };
  price.onclick = () => {sort = priceOrder[sort]; void refresh();};
  const viewButtons = [...form.querySelectorAll<HTMLButtonElement>("[data-view]")];
  function chooseView(view: string) {
    list = view === "list";
    viewButtons.forEach(option => option.setAttribute("aria-pressed", String(option.dataset.view === view)));
    inlineViews.forEach(option => option.setAttribute("aria-pressed", String(option.dataset.inlineView === view)));
  }
  chooseView(listingView());
  inlineViews.forEach(btn => {
    btn.onclick = () => {
      chooseView(btn.dataset.inlineView ?? "grid");
      page = 0;
      void render();
    };
  });
  inlineSorts.forEach(btn => {
    btn.onclick = () => {
      sort = btn.dataset.inlineSort === "sales_desc" ? "sales_desc" : "system";
      void refresh();
    };
  });
  if (inlinePriceOrder) inlinePriceOrder.onclick = () => {sort = priceOrder[sort]; void refresh();};
  inlineFacets.forEach(select => {
    select.onchange = () => {
      const key = select.dataset.inlineFacet ?? "";
      activeFilters.delete(key);
      if (select.value) activeFilters.append(key, select.value);
      void refresh();
    };
  });
  inlinePrices.forEach(input => {
    input.onchange = () => {
      const key = input.dataset.inlinePrice ?? "";
      activeFilters.delete(key);
      if (input.value.trim()) activeFilters.append(key, String(Math.round(Number(input.value) * 100)));
      void refresh();
    };
  });
  inlineToggles.forEach(btn => {
    btn.onclick = () => {
      const key = btn.dataset.inlineToggle ?? "";
      if (activeFilters.has(key)) activeFilters.delete(key);
      else activeFilters.set(key, "true");
      void refresh();
    };
  });
  inlineElements.forEach(btn => {
    btn.onclick = () => {
      const el = btn.dataset.inlineEl ?? "";
      const currentEls = activeFilters.getAll("attributes");
      activeFilters.delete("attributes");
      if (currentEls.includes(el)) {
        for (const item of currentEls) if (item !== el) activeFilters.append("attributes", item);
      } else {
        for (const item of currentEls) activeFilters.append("attributes", item);
        activeFilters.append("attributes", el);
      }
      void refresh();
    };
  });
  window.addEventListener("orfate:listing-view", () => {
    const preferred = listingView();
    if (list === (preferred === "list")) return;
    chooseView(preferred);
    page = 0;
    void render();
  });
  viewButtons.forEach(button => {
    button.onclick = () => {
      chooseView(button.dataset.view ?? "grid");
      page = 0;
      void render();
    };
  });
  form.onsubmit = event => {
    event.preventDefault();
    const values = new FormData(form);
    const min = form.elements.namedItem("price_min") as HTMLInputElement;
    const max = form.elements.namedItem("price_max") as HTMLInputElement;
    max.setCustomValidity(min.value && max.value && Number(min.value) > Number(max.value) ? t("Enter a maximum at least as large as the minimum.") : "");
    if (!form.reportValidity()) return;
    const updated = new URLSearchParams();
    for (const [key, raw] of values) {
      if (typeof raw === "string" && raw.trim()) {
        updated.append(key, key.startsWith("price_") ? String(Math.round(Number(raw) * 100)) : raw);
      }
    }
    activeFilters = updated;
    if (drawer.open) drawer.close();
    void refresh();
  };
  drawer.addEventListener("close", () => {
    if (result) syncFacets(result.filters);
  });
  for (const field of form.querySelectorAll("input[type=number]")) field.addEventListener("input", () => {
    (form.elements.namedItem("price_max") as HTMLInputElement).setCustomValidity("");
  });
  for (const width of [640, 899, 1199]) {
    matchMedia(`(max-width: ${width}px)`).addEventListener("change", () => {page = 0; void render();});
  }
  await refresh();
}
