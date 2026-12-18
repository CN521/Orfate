/**
 * Native Shopify Inbox trigger helper (Ruling 04 / V7 Plan A).
 * Opens the merchant's native Shopify Inbox chat widget without building a custom
 * chat window or passing any sensitive customer data.
 */

import {t} from "./language";
import {showToast} from "./toast";

function findInboxButton(root: Document | ShadowRoot): HTMLElement | null {
  const direct = root.querySelector<HTMLElement>(
    "button.chat-toggle, [data-spec='toggle-button'], [data-shopify-chat-toggle], button[aria-label*='chat' i]"
  );
  if (direct) return direct;
  const host = root.querySelector<HTMLElement>("#ShopifyChat, inbox-online-store-chat");
  if (host?.shadowRoot) {
    return (
      host.shadowRoot.querySelector<HTMLElement>(
        "button.chat-toggle, [data-spec='toggle-button'], button"
      ) ?? null
    );
  }
  return null;
}

export function openShopifyInbox(doc: Document = document): boolean {
  const trigger = findInboxButton(doc);
  if (!trigger) return false;
  trigger.click();
  return true;
}

export function initSupport() {
  document.addEventListener("click", event => {
    const target = event.target instanceof HTMLElement ? event.target.closest<HTMLElement>("[data-open-support]") : null;
    if (!target) return;
    if (openShopifyInbox(document)) {
      event.preventDefault();
      return;
    }
    if (target.tagName !== "A") {
      const fallback = (target.dataset.supportFallback || "").trim();
      if (fallback && (fallback.startsWith("/") || fallback.startsWith("https://"))) {
        location.assign(fallback);
        return;
      }
      showToast(t("Please use the chat button or visit our FAQ page for assistance."));
    }
  });
}

// WO19 temporary CI validation: storefront path.
