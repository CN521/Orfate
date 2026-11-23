import {batch, context, elementLabel, markerLabel, matched, personQuery} from "./catalog-context";
import type {ProductContext} from "./catalog-context";

export async function initCatalogSearch() {
  const cards = [...document.querySelectorAll<HTMLElement>("[data-page-search] [data-product-code]")];
  const codes = cards.map(card => card.dataset.productCode ?? "").filter(Boolean);
  const saved = context();
  const query = personQuery(saved && matched(saved.mode) ? saved : {mode:"self", period:"current"});
  let replies;
  try {
    replies = await batch<{products: Record<string, ProductContext>}>(`/products/context?${query}`, codes);
  } catch {
    try {
      replies = await batch<{products: Record<string, ProductContext>}>("/products/context?mode=all_attributed", codes);
    } catch {return;}
  }
  const byCode = new Map(replies.flatMap(reply => Object.entries(reply.products)));
  for (const card of cards) {
    const product = byCode.get(card.dataset.productCode ?? "");
    if (!product) continue;
    elementLabel(card.querySelector<HTMLElement>("[data-piece-attributes]")!, product.attributes);
    const marker = card.querySelector<HTMLElement>("[data-piece-marker]")!;
    marker.textContent = markerLabel(product.recommendation);
    marker.hidden = !marker.textContent;
  }
}
