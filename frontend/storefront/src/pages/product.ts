import {pageLocale, t} from "../language";
import {request, StorefrontError} from "../api";
import {setThemeElement} from "../appearance";
import {showToast} from "../toast";
import {mutateBag, openBag, orfateBagEnabled} from "./bag-client";
import {context, elementLabel, label, markerLabel, matched, people, personQuery, preparePeople, remember} from "./catalog-context";
import type {Context, Person, ProductContext} from "./catalog-context";
import {openPhoto} from "./photo-viewer";

type ProductDetails = ProductContext & {
  element: string | null; attributeless: boolean; promotions: {title: string; condition: string | null; ends_at: string | null}[];
  held: boolean; gifted: boolean; saved: boolean; waitlisted_variants: string[];
};

const notices: Record<string, string> = {
  wood:t("Wood represents growth, movement and renewal in the five-element tradition."),
  fire:t("Fire represents warmth, activity and expression in the five-element tradition."),
  earth:t("Earth represents steadiness, nourishment and change in the five-element tradition."),
  metal:t("Metal represents clarity, structure and refinement in the five-element tradition."),
  water:t("Water represents depth, flexibility and stillness in the five-element tradition."),
};

export async function initProduct() {
  const host = document.querySelector<HTMLElement>("[data-product-detail]");
  if (!host) return;
  const support = host.querySelector<HTMLAnchorElement>("[data-support-piece]");
  if (support && support.dataset.supportPiece) {
    const url = new URL(support.href);
    if (url.protocol === "https:" || url.origin === location.origin) {
      url.searchParams.set("piece", support.dataset.supportPiece);
      support.href = url.href;
    }
  }
  const gallery = host.querySelector<HTMLElement>("[data-product-gallery]");
  const imageButtons = [...(gallery?.querySelectorAll<HTMLButtonElement>("[data-photo-button]") ?? [])];
  const photos = [...(gallery?.querySelectorAll<HTMLElement>("[data-photo]") ?? [])];
  photos.forEach(photo => photo.addEventListener("click", () => {
    const image = photo.querySelector("img");
    if (image) openPhoto(image);
  }));
  let photo = 0;
  function showPhoto(index: number) {
    photos.forEach((image, position) => {image.hidden = index !== position;});
  }
  imageButtons.forEach((button, index) => button.onclick = () => {
    photo = index;
    imageButtons.forEach((option, position) => option.setAttribute("aria-pressed", String(position === index)));
    showPhoto(photo);
  });
  const hero = gallery?.querySelector<HTMLElement>("[data-product-hero]");
  hero?.addEventListener("pointerenter", event => {
    if (event.pointerType === "mouse" && photo === 0 && photos.length > 1) showPhoto(1);
  });
  hero?.addEventListener("pointerleave", () => showPhoto(photo));

  const form = host.querySelector<HTMLFormElement>(".shopify-product-form");
  const add = form?.querySelector<HTMLButtonElement>("[data-add-piece]");
  const waitlist = host.querySelector<HTMLButtonElement>("[data-waitlist]")!;
  const save = host.querySelector<HTMLButtonElement>("[data-favorite]")!;
  const sku = host.querySelector<HTMLElement>("[data-sku]")!;
  const price = host.querySelector<HTMLElement>("[data-variant-price]")!;
  const feedback = host.querySelector<HTMLElement>("[data-product-feedback]")!;
  const subjectLabel = host.querySelector<HTMLElement>("[data-shopping-subject]")!;
  const dialog = host.querySelector<HTMLDialogElement>("[data-shopping-people]")!;
  const chooser = host.querySelector<HTMLButtonElement>("[data-change-subject]")!;
  const code = host.dataset.productCode ?? "";
  const commerce = orfateBagEnabled();
  let adding = false;
  let buyReady = !commerce;
  let detail: ProductDetails | null = null;

  const variant = () => form?.querySelector<HTMLInputElement>("input[name=id]:checked");
  function showVariant() {
    const choice = variant();
    if (!choice) return;
    price.textContent = choice.dataset.price ?? "";
    sku.textContent = choice.dataset.sku ?? "";
    sku.parentElement!.hidden = !sku.textContent;
    const soldOut = choice.dataset.available !== "true";
    if (add) {
      add.disabled = soldOut || adding || !buyReady;
      add.textContent = soldOut ? t("Sold out") : adding ? t("Adding to bag…") : t("Add to bag");
    }
    waitlist.hidden = !soldOut || !detail;
    const registered = !!detail?.waitlisted_variants.includes(choice.value);
    waitlist.disabled = registered;
    waitlist.textContent = registered ? t("On the restock list") : t("Notify me when available");
  }
  form?.addEventListener("change", showVariant);
  showVariant();
  if (!code) return;

  const knownPeople = await people().catch((): Person[] => []);
  const own = knownPeople.find(person => person.self);
  const saved = context();
  const other = saved?.mode === "other" ? knownPeople.find(person => person.id === saved.profile && !person.self) : undefined;
  let selected: Person | undefined = other ?? (commerce && saved?.mode !== "self" ? undefined : own);
  let current: Context = other
    ? {mode:"other", profile:other.id, period:saved!.period}
    : selected || !commerce
      ? {mode:"self", profile:own?.id, period:saved?.period ?? "current"}
      : {mode:"all_attributed", period:"lifetime"};
  const fromUnmatched = location.hash === "#from-other-pieces";
  let pending: AbortController | undefined;

  function showDetail(result: ProductDetails) {
    setThemeElement(result.element);
    const attrs = host!.querySelector<HTMLElement>("[data-piece-attributes]")!;
    elementLabel(attrs, result.attributes);
    if (result.attributeless) {
      attrs.textContent = t("Without an element");
      attrs.hidden = false;
    }
    const marker = host!.querySelector<HTMLElement>("[data-piece-marker]")!;
    marker.textContent = markerLabel(result.recommendation);
    marker.hidden = !marker.textContent;
    const owned = host!.querySelector<HTMLElement>("[data-piece-owned]")!;
    owned.textContent = result.held ? t("In your collection") : result.gifted ? t("Previously bought for this person") : "";
    owned.hidden = !owned.textContent;
    const offers = host!.querySelector<HTMLElement>("[data-piece-promotions]")!;
    offers.replaceChildren();
    for (const promotion of result.promotions) {
      const item = document.createElement("li");
      const end = promotion.ends_at ? new Date(promotion.ends_at) : null;
      const expiry = end && Number.isFinite(end.getTime())
        ? t("Through {0}", new Intl.DateTimeFormat(pageLocale(), {dateStyle:"medium"}).format(end)) : "";
      item.textContent = [promotion.title, promotion.condition, expiry].filter(Boolean).join(" · ");
      offers.append(item);
    }
    offers.hidden = !result.promotions.length;
    const about = host!.querySelector<HTMLElement>("[data-element-about]")!;
    const element = result.element;
    about.hidden = !element || result.attributeless;
    if (element) {
      about.querySelector("h2")!.textContent = t("About {0}", label(element));
      about.querySelector("p")!.textContent = notices[element] ?? "";
    }
    save.hidden = false;
    save.textContent = result.saved ? t("Remove from favorites") : t("Save to favorites");
    save.setAttribute("aria-pressed", String(result.saved));
    showVariant();
  }

  async function refresh() {
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const query = personQuery(current);
    if (fromUnmatched) query.set("from_unmatched", "true");
    subjectLabel.textContent = selected?.self || (!selected && !commerce)
      ? t("Shopping for me") : selected ? t("Shopping for {0}", selected.name) : t("Shopping without a recipient");
    detail = null;
    save.hidden = true;
    waitlist.hidden = true;
    feedback.textContent = "";
    try {
      const details = request<ProductDetails>(`/products/${encodeURIComponent(code)}/context?${query}`, {
        redirectOnLogin:false, signal:controller.signal,
      });
      const favoriteQuery = new URLSearchParams({product_code:code});
      if (selected) favoriteQuery.set("profile_id",selected.id);
      const status = commerce
        ? request<{saved:boolean}>(`/wishlist/status?${favoriteQuery}`,{redirectOnLogin:false,signal:controller.signal}).catch(() => null)
        : Promise.resolve(null);
      const [result, favoriteStatus] = await Promise.all([details,status]);
      if (controller.signal.aborted) return;
      if (commerce) result.saved = favoriteStatus?.saved ?? false;
      detail = result;
      showDetail(result);
      subjectLabel.parentElement!.hidden = false;
      chooser.hidden = !knownPeople.length;
    } catch {
      if (!controller.signal.aborted) host!.querySelector<HTMLElement>("[data-piece-marker]")!.hidden = true;
    }
  }

  preparePeople(dialog, knownPeople, person => {
    selected = person;
    current = {mode:person.self ? "self" : "other", profile:person.id, period:person.current_available ? "current" : "lifetime"};
    remember(current);
    void refresh();
  }, true, commerce ? () => {
    selected = undefined;
    current = {mode:"all_attributed", period:"lifetime"};
    remember(current);
    void refresh();
  } : undefined);
  chooser.onclick = () => {
    dialog.showModal();
    dialog.addEventListener("close", () => chooser.focus(), {once:true});
  };
  save.onclick = async () => {
    const target = detail;
    if (!target) return;
    const query = new URLSearchParams();
    if (current.mode === "other" && current.profile) query.set("profile_id", current.profile);
    save.disabled = true;
    try {
      const answer = commerce
        ? await request<{saved:boolean}>("/wishlist", {method:"PUT",body:{saved:!target.saved,product_code:code,profile_id:selected?.id ?? null}})
        : await request<{saved:boolean}>(`/products/${encodeURIComponent(code)}/favorite?${query}`, {
          method:"PUT", body:{saved:!target.saved},
        });
      if (target === detail) {
        target.saved = answer.saved;
        showDetail(target);
        showToast(answer.saved ? t("Saved to favorites") : t("Removed from favorites"));
      }
    } catch (error) {feedback.textContent = error instanceof StorefrontError ? error.message : t("Unable to update favorites.");}
    finally {save.disabled = false;}
  };
  waitlist.onclick = async () => {
    const choice = variant();
    const target = detail;
    if (!choice || !target) return;
    waitlist.disabled = true;
    try {
      await request(`/products/${encodeURIComponent(code)}/waitlist`, {method:"PUT", body:{variant:choice.value}});
      target.waitlisted_variants.push(choice.value);
      feedback.textContent = t("You’re on the restock list.");
      showToast(t("You’re on the restock list."));
    } catch (error) {feedback.textContent = error instanceof StorefrontError ? error.message : t("Unable to join the restock list.");}
    finally {showVariant();}
  };
  form?.addEventListener("submit", async event => {
    const choice = variant();
    if (!choice || choice.dataset.available !== "true") {
      event.preventDefault();
      return;
    }
    if (matched(current.mode) && selected) remember(current);
    if (!commerce) return;
    event.preventDefault();
    if (adding) return;
    adding = true;
    feedback.textContent = "";
    showVariant();
    try {
      await mutateBag("POST", {product_code:code,variant_id:choice.value,quantity:1,profile_id:selected?.id ?? null});
      feedback.textContent = t("Added to your bag.");
      showToast(t("Added to your bag."));
      openBag(add ?? undefined);
    } catch (error) {
      feedback.textContent = error instanceof StorefrontError ? error.message : t("Unable to add this piece to your bag.");
    } finally {
      adding = false;
      showVariant();
    }
  });
  buyReady = true;
  showVariant();
  await refresh();
}
