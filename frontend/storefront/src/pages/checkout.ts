import {pageLocale, storePath, t} from "../language";
import {newRequestKey, request, StorefrontError} from "../api";
import {bagToken, readBag} from "./bag-client";
import type {Bag} from "./bag-client";
import {money} from "./catalog-context";
import {add, link, message} from "./home-controls";
import {paymentLink} from "./payment-link";

type Address = {
  label:string; recipient:string; line1:string; line2:string | null;
  city:string; state:string | null; postal_code:string; country:string; phone:string | null;
};
type Saved = Address & {id:string; profile_id:string;profile_name:string;is_default:boolean;self:boolean};
type Totals = {
  subtotal_minor:number;shipping_minor:number;discount_minor:number;tax_minor:number;total_minor:number;currency:string;
};
type Order = {
  order_no:string;group_no:string;payment_due_at:string;payment_url:string | null;totals:Totals;no_price_slip:boolean;
  payment_host?:string;payment_state?:"preparing" | "ready" | "review" | "closing" | "closed" | "paid";
};
type Quote = {
  quote_id:string;expires_at:string;address:Address;totals:Totals;no_price_slip:boolean;
  items:{id:string;title:string;variant_title:string | null;quantity:number;price_minor:number;recipient:string | null;is_gift:boolean}[];
};
const titles = [t("Subtotal"),t("Shipping"),t("Discount"),t("Tax"),t("Total")];
const amounts = ["subtotal_minor","shipping_minor","discount_minor","tax_minor","total_minor"] as const;
const fields = ["recipient","line1","line2","city","state","postal_code","country","phone"] as const;
type Phase = "contact" | "delivery" | "review";
const resumeKey = "orfate.checkout-payment.v1";

function rememberPayment(quoteId?:string) {
  try {
    if (quoteId) sessionStorage.setItem(resumeKey,quoteId);
    else sessionStorage.removeItem(resumeKey);
  } catch {/* Checkout can remain open when storage is unavailable. */}
}

function rememberedPayment() {
  try {return sessionStorage.getItem(resumeKey);} catch {return null;}
}

function addressText(address: Address) {
  return [address.recipient,address.line1,address.line2,address.city,address.state,address.postal_code,address.country]
    .filter(Boolean).join(", ");
}

function displayTotals(root: HTMLElement, totals: Totals) {
  root.replaceChildren();
  for (const [index,key] of amounts.entries()) {
    add(root,"dt",titles[index]);
    const amount = totals[key];
    const value = key === "discount_minor" && amount > 0 ? -amount : amount;
    add(root,"dd",money(value,totals.currency));
  }
}

function previewPayment(root: HTMLElement) {
  const status = root.querySelector<HTMLElement>("[data-payment-status]");
  if (!status) return;
  const order = new URL(location.href).searchParams.get("order") ?? "";
  if (!/^OF-[A-F0-9]{32}$/.test(order)) {
    status.textContent = t("We couldn’t find this order.");
    return;
  }
  void request<Order>(`/checkout/preview?order=${encodeURIComponent(order)}`,{
    cartToken:bagToken(),redirectOnLogin:false,
  }).then(result => {
    root.querySelector<HTMLElement>("[data-payment-order]")!.textContent = result.order_no;
    root.querySelector<HTMLElement>("[data-payment-deadline]")!.textContent =
      new Intl.DateTimeFormat(pageLocale(),{dateStyle:"medium",timeStyle:"short"}).format(new Date(result.payment_due_at));
    root.querySelector<HTMLElement>("[data-payment-total]")!.textContent = money(result.totals.total_minor,result.totals.currency);
    root.querySelector<HTMLElement>("[data-payment-gift]")!.hidden = !result.no_price_slip;
    root.querySelector<HTMLElement>("[data-payment-summary]")!.hidden = false;
    status.textContent = "";
  }).catch(error => {status.textContent = message(error);});
}

export async function initCheckout() {
  const payment = document.querySelector<HTMLElement>("[data-payment-preview]");
  if (payment) {
    previewPayment(payment);
    return;
  }
  const section = document.querySelector<HTMLElement>("[data-checkout-page]");
  if (!section || !section.querySelector("[data-checkout-contact]")) return;
  const root = section;
  const find = <T extends HTMLElement>(selector: string) => root.querySelector<T>(selector)!;
  const status = find<HTMLElement>("[data-checkout-status]");
  const progress = find<HTMLOListElement>(".checkout-progress");
  const contact = find<HTMLFormElement>("[data-checkout-contact]");
  const delivery = find<HTMLFormElement>("[data-checkout-delivery]");
  const review = find<HTMLFormElement>("[data-checkout-review]");
  const group = find<HTMLFieldSetElement>("[data-checkout-address-fields]");
  const saved = find<HTMLSelectElement>("[name=address_id]");
  const savedPreview = find<HTMLElement>("[data-saved-address-preview]");
  const email = find<HTMLInputElement>("[name=email]");
  const confirmed = find<HTMLInputElement>("[name=recipients_confirmed]");
  const place = review.querySelector<HTMLButtonElement>("button[type=submit]")!;
  const orderBack = review.querySelector<HTMLButtonElement>("[data-checkout-back]")!;
  const quoteButton = delivery.querySelector<HTMLButtonElement>("button[type=submit]")!;
  let addresses: Saved[] = [];
  let quote: Quote | undefined;
  let bag: Bag | undefined;
  let pendingQuote: AbortController | undefined;
  let orderKey: string | undefined;
  let current: Phase | undefined;
  let placing = false;
  const steps = {contact,delivery,review};

  async function showPayment(quoteId:string, initial?:Order) {
    for (const form of Object.values(steps)) form.hidden = true;
    progress.hidden = true;
    status.textContent = t("Checking payment status…");
    const states = {
      preparing:t("Preparing your payment link…"),
      closing:t("We’re confirming the closure of this order."),
      review:t("This order needs review before payment can continue."),
      closed:t("This order has been closed."),
      paid:t("Payment received."),
    };
    for (let attempt = 0; attempt < 6; attempt++) {
      let result: Order;
      try {
        result = attempt === 0 && initial ? initial : await readPayment(quoteId);
      } catch (error) {
        if (attempt === 0 && !initial && error instanceof StorefrontError
          && ["not_found","cart_token_invalid","payment_link_expired"].includes(error.code)) {
          rememberPayment();
          await loadCheckout();
          return;
        }
        status.textContent = message(error);
        break;
      }
      if (!result.payment_state || result.payment_state === "ready") {
        const target = paymentLink(result);
        if (!target) {
          status.textContent = t("The payment link is unavailable.");
          break;
        }
        if (!result.payment_state) {
          rememberPayment();
          location.assign(target.href);
          return;
        }
        status.textContent = t("Your payment link is ready.") + " ";
        link(status,t("Continue to Shopify payment"),target.href);
        return;
      }
      status.textContent = states[result.payment_state];
      if (result.payment_state === "closed" || result.payment_state === "paid") {
        rememberPayment();
        return;
      }
      if (result.payment_state === "review" || attempt === 5) break;
      await new Promise(resolve => setTimeout(resolve,2000));
    }
    const check = add(status,"button",t("Check payment status"),"btn btn-outline");
    check.type = "button";
    check.onclick = async () => {
      await showPayment(quoteId);
      if (document.activeElement === document.body) {
        status.querySelector<HTMLElement>("button,a")?.focus();
      }
    };
  }

  function readPayment(quoteId:string) {
    return request<Order>(`/checkout/payment?quote_id=${encodeURIComponent(quoteId)}`,{
      cartToken:bagToken(),redirectOnLogin:false,
    });
  }

  function switchTo(phase: Phase) {
    pendingQuote?.abort();
    current = phase;
    steps[phase].hidden = false;
    for (const [step,form] of Object.entries(steps)) {
      if (step !== phase) form.hidden = true;
    }
    progress.hidden = false;
    progress.querySelectorAll<HTMLElement>("[data-checkout-progress]").forEach(item => {
      if (item.dataset.checkoutProgress === phase) item.setAttribute("aria-current","step");
      else item.removeAttribute("aria-current");
    });
    status.replaceChildren();
    const heading = steps[phase].querySelector<HTMLElement>("h2");
    heading?.focus();
    if (heading) {
      window.setTimeout(() => {
        if (current === phase && (document.activeElement === document.body || document.activeElement === null)) {
          heading.focus();
        }
      }, 60);
    }
  }

  function feedback(error: unknown) {
    status.textContent = message(error);
    if (!(error instanceof StorefrontError)) return;
    const ids = Array.isArray(error.details.lines) ? error.details.lines : [];
    if (ids.length && bag) {
      const list = add(status,"ul");
      for (const line of bag.items.filter(item => ids.includes(item.id))) {
        add(list,"li",[line.title,line.variant_title].filter(Boolean).join(" · "));
      }
      root.querySelectorAll<HTMLElement>("[data-checkout-line]").forEach(line => {
        line.classList.toggle("checkout-line-unavailable",ids.includes(line.dataset.checkoutLine));
      });
    }
    if (ids.length || error.code === "cart_empty" || error.code === "quote_changed") {
      link(status,t("Review your shopping bag"),root.dataset.bagUrl || storePath("/cart"));
    }
  }

  function displayAddressChoice() {
    const address = addresses.find(item => item.id === saved.value);
    group.hidden = !!address;
    group.disabled = !!address;
    savedPreview.hidden = !address;
    savedPreview.textContent = address ? addressText(address) : "";
  }

  function buildAddresses() {
    saved.replaceChildren(new Option(t("Enter a new address"),""));
    find<HTMLElement>("[data-saved-address-control]").hidden = !addresses.length;
    for (const address of addresses) {
      saved.add(new Option(`${address.profile_name} · ${address.label}`,address.id));
    }
    const labels = new Set(bag?.items.map(item => item.profile_id));
    if (labels.size === 1) {
      const [person] = labels;
      const preferred = addresses.find(address => address.is_default &&
        (person ? address.profile_id === person : address.self));
      saved.value = preferred?.id ?? "";
    }
    displayAddressChoice();
  }

  function displayQuote(data: Quote) {
    quote = data;
    orderKey = newRequestKey();
    const list = find<HTMLElement>("[data-checkout-items]");
    list.replaceChildren();
    for (const item of data.items) {
      const entry = add(list,"li");
      entry.dataset.checkoutLine = item.id;
      add(entry,"strong",item.title);
      add(entry,"p",[t("Qty {0}", item.quantity),item.variant_title,item.recipient ? t("For {0}", item.recipient) : null].filter(Boolean).join(" · "));
      add(entry,"p",money(item.quantity * item.price_minor,data.totals.currency));
    }
    find<HTMLElement>("[data-checkout-destination]").textContent = addressText(data.address);
    find<HTMLElement>("[data-checkout-email]").textContent = email.value.trim();
    find<HTMLElement>("[data-checkout-gift]").hidden = !data.no_price_slip;
    displayTotals(find("[data-checkout-totals]"),data.totals);
    confirmed.checked = false;
    switchTo("review");
  }

  saved.addEventListener("change",displayAddressChoice);
  for (const trigger of root.querySelectorAll<HTMLButtonElement>("[data-checkout-back]")) {
    trigger.onclick = () => switchTo(trigger.dataset.checkoutBack === "contact" ? "contact" : "delivery");
  }
  contact.onsubmit = event => {
    event.preventDefault();
    switchTo("delivery");
  };
  delivery.onsubmit = async event => {
    event.preventDefault();
    if (quoteButton.disabled || current !== "delivery") return;
    pendingQuote?.abort();
    const controller = new AbortController();
    pendingQuote = controller;
    quoteButton.disabled = true;
    status.textContent = t("Checking prices and stock…");
    const typed = new FormData(delivery);
    const address = Object.fromEntries(fields.map(key => {
      const value = String(typed.get(key) ?? "").trim();
      return [key,(key === "country" ? value.toUpperCase() : value) || null];
    }));
    const payload = saved.value
      ? {email:email.value.trim(),address_id:saved.value}
      : {email:email.value.trim(),address:{label:t("Checkout"),...address}};
    try {
      const result = await request<Quote>("/checkout/quote",{
        method:"POST",cartToken:bagToken(),body:payload,redirectOnLogin:false,signal:controller.signal,
      });
      if (!controller.signal.aborted) displayQuote(result);
    } catch (error) {
      if (!controller.signal.aborted) feedback(error);
    } finally {
      if (pendingQuote === controller) quoteButton.disabled = false;
    }
  };
  review.onsubmit = async event => {
    event.preventDefault();
    if (placing || !quote || !confirmed.checked || !orderKey) return;
    placing = true;
    place.disabled = true;
    orderBack.disabled = true;
    status.textContent = t("Preparing your payment link…");
    const quoteId = quote.quote_id;
    rememberPayment(quoteId);
    try {
      const result = await request<Order>("/checkout",{
        method:"POST",body:{quote_id:quoteId,recipients_confirmed:true},
        cartToken:bagToken(),redirectOnLogin:false,idempotencyKey:orderKey,
      });
      await showPayment(quoteId,result);
    } catch (error) {
      if (error instanceof StorefrontError && error.status >= 400 && error.status < 500
        && ![408,429].includes(error.status)) rememberPayment();
      feedback(error);
    }
    finally {
      placing = false;
      orderBack.disabled = false;
      place.disabled = false;
    }
  };

  async function loadCheckout() {
    status.textContent = t("Loading your bag…");
    try {
      bag = await readBag();
      if (!bag.count) {
        status.textContent = t("Your shopping bag is empty.");
        return;
      }
      if (bag.authenticated) {
        const result = await request<{addresses:Saved[]}>("/checkout/addresses",{redirectOnLogin:false}).catch(() => null);
        addresses = result?.addresses ?? [];
      }
      buildAddresses();
      switchTo("contact");
    } catch (error) {feedback(error);}
  }

  const savedQuote = rememberedPayment();
  if (savedQuote) await showPayment(savedQuote);
  else await loadCheckout();
}
