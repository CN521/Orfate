import {t} from "../language";
const known = new WeakSet<HTMLFormElement>();
const groups = [["products", t("Pieces")], ["articles", t("Journal")], ["pages", t("Pages")]] as const;

function setup(form: HTMLFormElement, initial?: EventTarget | null) {
  const input = form.querySelector<HTMLInputElement>("input[type=search]");
  const host = form.querySelector<HTMLElement>("[data-suggestions]");
  const status = form.querySelector<HTMLElement>("[data-search-status]");
  if (!input || !host || !status || !form.dataset.suggestUrl || known.has(form)) return;
  known.add(form);
  let wait: number | undefined, request: AbortController | undefined;
  const dismiss = () => {
    window.clearTimeout(wait);
    request?.abort();
    host.hidden = true;
    status.textContent = "";
  };

  const suggestions = async (term: string) => {
    request?.abort();
    const active = new AbortController();
    request = active;
    try {
      const endpoint = new URL(form.dataset.suggestUrl + ".json", location.origin);
      if (endpoint.origin !== location.origin) return;
      endpoint.searchParams.set("q", term);
      endpoint.searchParams.set("resources[type]", "product,article,page");
      endpoint.searchParams.set("resources[limit]", "6");
      const reply = await fetch(endpoint, {signal: active.signal, headers: {Accept: "application/json"}});
      if (!reply.ok) throw new Error(t("Search unavailable"));
      const result = (await reply.json()).resources?.results;
      if (active.signal.aborted || (document.activeElement !== input && !form.contains(document.activeElement))) return;
      host.replaceChildren();
      let count = 0;
      for (const [key, label] of groups) {
        if (!Array.isArray(result?.[key]) || !result[key].length) continue;
        const labelNode = document.createElement("h2");
        labelNode.textContent = label;
        const list = document.createElement("ul");
        for (const item of result[key]) {
          if (typeof item?.title !== "string" || typeof item.url !== "string") continue;
          const url = new URL(item.url, location.origin);
          if (url.origin !== location.origin) continue;
          const link = document.createElement("a");
          link.textContent = item.title;
          link.href = url.href;
          const li = document.createElement("li");
          li.append(link);
          list.append(li);
          count += 1;
        }
        if (list.childElementCount) host.append(labelNode, list);
      }
      host.hidden = count === 0;
      status.textContent = count === 0 ? t("No suggestions. Submit to see search results.") : `${count} suggestions available.`;
    } catch {
      if (!active.signal.aborted) { host.hidden = true; status.textContent = t("Suggestions are unavailable. You can still submit your search."); }
    }
  };

  const change = () => {
    dismiss();
    const term = input.value.trim();
    if (term.length >= 2) wait = window.setTimeout(() => void suggestions(term), 175);
  };
  input.addEventListener("input", change);
  input.addEventListener("focus", change);
  form.addEventListener("focusout", event => {
    if (!(event.relatedTarget instanceof Node) || !form.contains(event.relatedTarget)) dismiss();
  });
  form.addEventListener("keydown", event => {
    if (event.key === "Escape" && !host.hidden) {
      event.preventDefault();
      event.stopPropagation();
      input.focus();
      dismiss();
    }
    if (event.key === "ArrowDown" && event.target === input && !host.hidden) {
      event.preventDefault();
      host.querySelector("a")?.focus();
    }
  });
  if (initial === input) change();
}

export function initSearch(initial?: EventTarget | null) {
  const mount = () => document.querySelectorAll<HTMLFormElement>("[data-search]").forEach(form => setup(form, initial));
  mount();
  document.addEventListener("shopify:section:load", mount);
}
