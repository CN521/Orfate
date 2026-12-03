import {t} from "../language";
import {request} from "../api";

export const modes = ["self", "other", "all_attributed", "all_attributeless"] as const;
export const elements = ["wood", "fire", "earth", "metal", "water"] as const;
export type Mode = typeof modes[number];
export type Period = "current" | "lifetime";
export type Context = {mode: Mode; profile?: string; period: Period};
export type Person = {id: string; name: string; self: boolean; current_available: boolean; group?:string | null; element?:string | null};
export type ProductContext = {attributes: string[]; recommendation: Period[]};
export type CatalogItem = ProductContext & {code: string};
export type Card = {
  title: string; handle: string; images: string[]; price_minor: number | null; currency: string | null;
  in_stock: boolean; has_unavailable_variant?: boolean; materials?: string[];
  promotion?: {title: string; condition: string | null} | null;
};
export type Listing = {
  sections: Partial<Record<"pieces" | "recommended" | "attributeless" | "unmatched", CatalogItem[]>>;
  filters: {categories: string[]; materials: string[]; series: string[]};
  current_available: boolean; reading_available: boolean; no_recommendation: boolean;
  period: Period; element: string | null;
};

const key = "orfate.shopping.v1";
export const label = (value: string) => t(value.charAt(0).toUpperCase() + value.slice(1));
export const matched = (mode: Mode) => mode === "self" || mode === "other";

export function context(): Context | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (value && modes.includes(value.mode) && ["current", "lifetime"].includes(value.period)) return value;
  } catch { /* The native storefront remains accessible. */ }
  return null;
}

export function remember(value: Context) {
  try {sessionStorage.setItem(key, JSON.stringify(value));}
  catch { /* Keep context on the current page when storage is unavailable. */ }
}

export function personQuery(value: Context) {
  const query = new URLSearchParams({mode:value.mode, period:value.period});
  if (value.mode === "other" && value.profile) query.set("profile_id", value.profile);
  return query;
}

export function attachEntry(link: HTMLAnchorElement, code: string, unmatched: boolean) {
  // The fragment stays in the browser, including when opening a card in a new tab.
  link.hash = unmatched ? "from-other-pieces" : "";
  link.dataset.piece = code;
}

export const people = (signal?: AbortSignal) => request<{people: Person[]}>("/listing/people", {
  redirectOnLogin:false, signal,
}).then(result => result.people);

export function markerLabel(periods: Period[]) {
  const labels = [];
  if (periods.includes("current")) labels.push(t("Current"));
  if (periods.includes("lifetime")) labels.push(t("Lifetime"));
  return labels.length ? t("In your reading · {0}", labels.join(` ${t("and")} `)) : "";
}

export function elementLabel(container: HTMLElement, attributes: string[]) {
  container.replaceChildren();
  for (const item of attributes) {
    const chip = document.createElement("span");
    chip.className = "attribute-chip";
    if (elements.some(element => item === element)) chip.dataset.element = item;
    chip.textContent = label(item);
    container.append(chip);
  }
  container.hidden = !attributes.length;
}

export function preparePeople(dialog: HTMLDialogElement, entries: Person[], select: (person: Person) => void, includeSelf: boolean, clear?: () => void) {
  const list = dialog.querySelector<HTMLElement>("[data-people-options]")!;
  const available = entries.filter(person => includeSelf || !person.self);
  list.replaceChildren();
  if (clear) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline";
    button.textContent = t("No recipient");
    button.onclick = () => {dialog.close(); clear();};
    list.append(button);
  }
  let previousGroup: string | null = null;
  const grouped = available.some(person => person.group);
  for (const person of available) {
    const group = person.self || !grouped ? null : person.group || t("Ungrouped");
    if (group && group !== previousGroup) {
      const heading = document.createElement("p");
      heading.className = "people-group-name";
      heading.textContent = group;
      list.append(heading);
    }
    previousGroup = group;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline";
    button.textContent = person.self ? `${person.name} ${t("(me)")}` : person.name;
    if (person.element && elements.some(element => person.element === element)) {
      button.classList.add("attribute-chip");
      button.dataset.element = person.element;
    }
    button.onclick = () => {
      dialog.close();
      select(person);
    };
    list.append(button);
  }
  const empty = dialog.querySelector<HTMLElement>("[data-people-empty]");
  if (empty) empty.hidden = available.length > 0;
}

export function money(amount: number | null, currency: string | null) {
  if (amount === null || !currency) return "";
  try {return new Intl.NumberFormat(document.documentElement.lang || "en", {style:"currency", currency}).format(amount / 100);}
  catch {return "";}
}

export async function batch<T>(path: string, codes: string[], signal?: AbortSignal) {
  const unique = [...new Set(codes)];
  const replies = [];
  for (let start = 0; start < unique.length; start += 60) {
    replies.push(await request<T>(path, {
      method:"POST", body:{codes:unique.slice(start, start + 60)}, redirectOnLogin:false, signal,
    }));
  }
  return replies;
}
