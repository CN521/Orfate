import { initAppearance, setThemeElement } from "./appearance";
import {consumeQrCode} from "./pages/verify-code";

let navToastTimer: number | undefined;
function showNavToast(message: string) {
  const text = message.trim();
  if (!text) return;
  const el = document.getElementById("orfate-toast");
  if (!el) return;
  el.textContent = text;
  el.classList.add("show");
  window.clearTimeout(navToastTimer);
  navToastTimer = window.setTimeout(() => el.classList.remove("show"), 2600);
}

const bound = new WeakSet<HTMLElement>();
const verifyPage = document.querySelector<HTMLElement>("[data-verify-piece]");
if (verifyPage) {
  const qr = consumeQrCode(new URL(location.href));
  if (qr) history.replaceState(history.state,"",qr.url);
  void import("./pages/verification").then(module => module.initVerification(verifyPage, qr?.code));
}

function setupNavigation() {
  document.querySelectorAll<HTMLElement>("[data-open-dialog]").forEach(trigger => {
    if (bound.has(trigger)) return;
    bound.add(trigger);
    trigger.addEventListener("click", () => {
      const dialog = document.getElementById(trigger.dataset.openDialog ?? "");
      if (!(dialog instanceof HTMLDialogElement)) return;
      dialog.showModal();
      dialog.querySelector<HTMLInputElement>("input[type=search]")?.focus();
      dialog.addEventListener("close", () => trigger.focus(), {once: true});
    });
  });
  document.querySelectorAll<HTMLDialogElement>("dialog.drawer").forEach(dialog => {
    if (bound.has(dialog)) return;
    bound.add(dialog);
    dialog.addEventListener("click", event => {
      if (event.target !== dialog) return;
      const edge = dialog.getBoundingClientRect();
      if (event.clientX < edge.left || event.clientX > edge.right ||
          event.clientY < edge.top || event.clientY > edge.bottom) dialog.close();
    });
  });
  document.querySelectorAll<HTMLDetailsElement>("[data-hover-menu]").forEach(menu => {
    if (bound.has(menu)) return;
    bound.add(menu);
    let timer: number | undefined;
    menu.addEventListener("pointerenter", event => {
      if (event.pointerType === "mouse") { window.clearTimeout(timer); menu.open = true; }
    });
    menu.addEventListener("pointerleave", event => {
      if (event.pointerType === "mouse") timer = window.setTimeout(() => {
        if (!menu.contains(document.activeElement)) menu.open = false;
      }, 160);
    });
    menu.addEventListener("keydown", event => {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        menu.querySelector("summary")?.focus();
      }
    });
    menu.addEventListener("focusout", event => {
      if (!(event.relatedTarget instanceof Node) || !menu.contains(event.relatedTarget)) menu.open = false;
    });
  });
  document.querySelectorAll<HTMLElement>(".desktop-search").forEach(wrapper => {
    if (bound.has(wrapper)) return;
    bound.add(wrapper);
    const input = wrapper.querySelector<HTMLInputElement>("input[type=search]");
    const button = wrapper.querySelector<HTMLButtonElement>("button[type=submit]");
    if (!input || !button) return;
    const collapse = () => {
      if (!input.value.trim() && !wrapper.contains(document.activeElement)) {
        wrapper.setAttribute("data-search-collapsed", "true");
      }
    };
    const expand = () => wrapper.removeAttribute("data-search-collapsed");
    if (!input.value.trim()) wrapper.setAttribute("data-search-collapsed", "true");
    button.addEventListener("click", event => {
      if (wrapper.hasAttribute("data-search-collapsed")) {
        event.preventDefault();
        expand();
        input.focus();
      }
    });
    input.addEventListener("focus", expand);
    input.addEventListener("keydown", event => {
      if (event.key === "Escape" && !input.value.trim()) {
        input.blur();
        collapse();
      }
    });
    wrapper.addEventListener("focusout", () => window.setTimeout(collapse, 120));
  });
  document.querySelectorAll<HTMLElement>("[data-coming-soon]").forEach(trigger => {
    if (bound.has(trigger)) return;
    bound.add(trigger);
    trigger.addEventListener("click", event => {
      event.preventDefault();
      const drawer = trigger.closest<HTMLDialogElement>("dialog[open]");
      if (drawer) drawer.close();
      showNavToast(trigger.dataset.comingSoon || "");
    });
  });
  document.querySelectorAll<HTMLElement>("[data-faq-page]").forEach(faq => {
    if (bound.has(faq)) return;
    bound.add(faq);
    const tabs = [...faq.querySelectorAll<HTMLButtonElement>("[data-faq-tab]")];
    const items = [...faq.querySelectorAll<HTMLElement>("[data-faq-group]")];
    tabs.forEach(tab => {
      tab.addEventListener("click", () => {
        const idx = tab.dataset.faqTab ?? "0";
        tabs.forEach(t => t.setAttribute("aria-selected", String(t === tab)));
        items.forEach(item => { item.hidden = item.dataset.faqGroup !== idx; });
      });
    });
  });
}

initAppearance();
setupNavigation();
document.addEventListener("shopify:section:load", setupNavigation);
window.addEventListener("orfate:theme", event => {
  if (event instanceof CustomEvent) setThemeElement(event.detail);
});

if (document.querySelector("[data-open-support]")) {
  void import("./support").then(module => module.initSupport());
}
if (document.querySelector("[data-carousel],[data-reveal],[data-piece-shelf]")) {
  void import("./pages/editorial").then(module => module.initEditorial());
}
if (document.querySelector("[data-editorial],.shopify-policy__body")) {
  void import("./pages/content").then(module => module.initContent());
}
if (document.querySelector("[data-account-details]")) {
  void import("./pages/account").then(module => module.initAccount());
}
if (document.querySelector("[data-my-home]")) {
  void import("./pages/my-home").then(module => module.initHome());
}
if (document.querySelector("[data-reading-workflow]")) {
  void import("./pages/reading").then(module => module.initReading());
}
if (document.querySelector("[data-catalog][data-overall]")) {
  void import("./pages/collection").then(module => module.initCollection());
}
if (document.querySelector("[data-product-detail]")) {
  void import("./pages/product").then(module => module.initProduct());
}
if (document.body.hasAttribute("data-orfate-bag")) {
  let bagInitialized = false;
  let bagFailed = false;
  let pendingTrigger: HTMLElement | null = null;
  const drawer = document.querySelector<HTMLDialogElement>("[data-bag-drawer]");
  for (const trigger of document.querySelectorAll<HTMLAnchorElement>("[data-open-bag]")) {
    trigger.addEventListener("click", event => {
      if (bagInitialized || bagFailed || !drawer || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      pendingTrigger = trigger;
    });
  }
  void import("./pages/shopping-bag")
    .then(module => {
      bagInitialized = true;
      const trigger = pendingTrigger;
      pendingTrigger = null;
      module.initShoppingBag(trigger);
    })
    .catch(() => {
      bagFailed = true;
      if (drawer) drawer.dataset.bagReady = "failed";
      const trigger = pendingTrigger;
      pendingTrigger = null;
      if (trigger instanceof HTMLAnchorElement) location.assign(trigger.href);
    });
}
if (document.querySelector("[data-checkout-contact],[data-payment-status]")) {
  void import("./pages/checkout").then(module => module.initCheckout());
}
if (document.querySelector("[data-orders],[data-order-lookup]")) {
  void import("./pages/orders").then(module => module.initOrders());
}
if (document.querySelector("[data-aftersales-content]")) {
  void import("./pages/aftersales").then(module => module.initAfterSales());
}
if (document.querySelector("[data-email-preferences]")) {
  void import("./pages/email-preferences").then(module => module.initEmailPreferences());
}
if (document.querySelector("[data-holdings-page]")) {
  void import("./pages/holdings").then(module => module.initHoldings());
}
if (document.querySelector("[data-page-search]")) {
  void import("./pages/search").then(module => module.initSearch());
  void import("./pages/catalog-search").then(module => module.initCatalogSearch());
} else {
  const loadSearch = (event: FocusEvent) => {
    if (!(event.target instanceof HTMLElement) || !event.target.closest("[data-search]")) return;
    document.removeEventListener("focusin", loadSearch);
    void import("./pages/search").then(module => module.initSearch(event.target));
  };
  document.addEventListener("focusin", loadSearch);
}
