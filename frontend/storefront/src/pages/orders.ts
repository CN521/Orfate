import {pageLocale, t} from "../language";
import {newRequestKey, request, StorefrontError} from "../api";
import {money} from "./catalog-context";
import {add, link, message} from "./home-controls";
import {paymentLink} from "./payment-link";

type Amounts = Record<"subtotal_minor" | "discount_minor" | "shipping_minor" | "tax_minor" | "total_minor",number> & {currency:string};
type Summary = {
  order_no:string; status:string; created_at:string; paid_at:string | null;
  cancelled_at:string | null; cancellation_reason:string | null;
  refund_at:string | null; refund_minor:number; totals:Amounts;
};
type Order = Summary & {
  group_no:string; no_price_slip:boolean; payment_url:string | null;
  payment_host?:string; cancellation_pending?:boolean; cancellation_review?:boolean;
  payment_due_at:string | null; can_cancel:boolean; status_times:Record<string,string>;
  holding:{include_when_delivered:boolean | null} | null;
  items:{title:string;variant_title:string | null;recipient:string | null;
    is_gift:boolean;unit_price_minor:number | null;paid_minor:number | null;photo_ids?:number[];
    item_id?:number;piece_no?:string;can_add_holding?:boolean;can_request_aftersale?:boolean;aftersale_no?:string}[];
  shipments:{carrier:string | null;tracking_no:string | null;shipped_at:string;delivered_at?:string | null;
    delivery_confirmation_method?:string | null}[];
  related_orders:{order_no:string;status:string}[];
};
const states:Record<string,string> = {
  pending_payment:t("Awaiting payment"),design_confirmed:t("Awaiting payment"),paid:t("Paid"),shipped:t("Shipped"),
  in_transit:t("In transit"),delivered:t("Delivered"),cancelled:t("Cancelled"),
  in_production:t("In production"),finished_pending_confirm:t("Waiting for confirmation"),
};
const orderNo = /^OF-[A-F0-9]{32}$/;
const date = (at:string) => new Intl.DateTimeFormat(pageLocale(),{dateStyle:"medium",timeStyle:"short"}).format(new Date(at));
const state = (value:string) => states[value] ?? t("Processing");
const href = (reference:string) => `?order=${encodeURIComponent(reference)}`;

function facts(root:HTMLElement, summary:Summary) {
  const totals = summary.totals;
  add(root,"p",state(summary.status));
  add(root,"p",t("Ordered {0}", date(summary.created_at)));
  const values = add(root,"dl",undefined,"checkout-totals");
  const amounts = {
    "Items":totals.subtotal_minor, "Discount":-totals.discount_minor || 0,
    "Shipping":totals.shipping_minor, "Tax":totals.tax_minor, "Total":totals.total_minor,
  };
  for (const [label,minor] of Object.entries(amounts)) {
    add(values,"dt",label);
    add(values,"dd",money(minor,totals.currency));
  }
  if (summary.refund_at) add(root,"p",t("Refunded {0} on {1}", money(summary.refund_minor,totals.currency), date(summary.refund_at)));
  if (summary.cancellation_reason === "payment_expired") add(root,"p",t("The payment window ended."));
}

function setupLookup(form:HTMLFormElement) {
  const root = form.parentElement!;
  const status = root.querySelector<HTMLElement>("[data-order-status]")!;
  const content = root.querySelector<HTMLElement>("[data-order-content]")!;
  const submit = form.querySelector<HTMLButtonElement>("[type=submit]")!;
  form.onsubmit = async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    content.replaceChildren();
    status.textContent = t("Looking up your order…");
    const fields = new FormData(form);
    try {
      const result = await request<Summary>("/orders/lookup",{
        method:"POST",redirectOnLogin:false,
        body:{order_no:String(fields.get("order_no")).trim().toUpperCase(),email:String(fields.get("email")).trim()},
      });
      const heading = add(content,"h2",result.order_no,"t-h3");
      heading.tabIndex = -1;
      facts(content,result);
      status.textContent = "";
      heading.focus();
    } catch (error) {status.textContent = message(error);}
    finally {submit.disabled = false;}
  };
}

function renderHolding(root:HTMLElement, order:Order, status:HTMLElement) {
  if (!order.holding) return;
  const section = add(root,"section",undefined,"home-card");
  add(section,"h2",t("Add to My Pieces after delivery?"),"t-h3");
  const result = add(section,"p");
  const actions = add(section,"div",undefined,"checkout-actions");
  const yes = add(actions,"button",t("Yes, add my pieces"),"btn btn-outline");
  const no = add(actions,"button",t("No, thanks"),"btn btn-outline");
  function show(answer:boolean | null) {
    yes.setAttribute("aria-pressed",String(answer === true));
    no.setAttribute("aria-pressed",String(answer === false));
    result.textContent = answer === null ? "" : answer
      ? t("Your pieces will be added after delivery.") : t("Your pieces will stay off your list.");
  }
  async function update(answer:boolean) {
    yes.disabled = no.disabled = true;
    status.textContent = "";
    try {
      const reply = await request<{include_when_delivered:boolean}>(`/orders/${order.order_no}/holding`,{
        method:"PATCH",body:{include_when_delivered:answer},
      });
      show(reply.include_when_delivered);
      status.textContent = t("Preference saved.");
    } catch (error) {status.textContent = message(error);}
    finally {yes.disabled = no.disabled = false;}
  }
  yes.onclick = () => void update(true);
  no.onclick = () => void update(false);
  show(order.holding.include_when_delivered);
}

function renderCancellation(root:HTMLElement, order:Order, status:HTMLElement, onCancelled:(next:Order)=>void) {
  if (!order.can_cancel) return;
  const controls = add(root,"details",undefined,"home-card");
  add(controls,"summary",t("Cancel order"));
  const explanation = add(controls,"p",t("Cancel this order?"));
  const confirm = add(controls,"button",t("Confirm cancellation"),"btn btn-outline");
  let fee:number | undefined;
  let key = newRequestKey();
  confirm.onclick = async () => {
    confirm.disabled = true;
    status.textContent = "";
    try {
      const result = await request<Order>(`/orders/${order.order_no}/cancel`,{
        method:"POST",body:{confirmed_fee_minor:fee},idempotencyKey:key,
      });
      onCancelled(result);
      status.textContent = result.cancellation_review ? t("Cancellation under review.") :
        result.cancellation_pending ? t("Cancellation requested.") : t("Order cancelled.");
    } catch (error) {
      const quoted = error instanceof StorefrontError ? error.details.fee_minor : undefined;
      if (error instanceof StorefrontError && error.code === "cancel_fee_required" && typeof quoted === "number") {
        fee = quoted;
        key = newRequestKey();
        explanation.textContent = t("This cancellation has a {0} fee.", money(fee,order.totals.currency));
        confirm.textContent = t("Accept fee and cancel");
      } else status.textContent = message(error);
    } finally {confirm.disabled = false;}
  };
}

function renderCard(row:HTMLElement, order:Order, piece:Order["items"][number], status:HTMLElement) {
  if (!piece.piece_no || !piece.item_id) return;
  const path = `/orders/${order.order_no}/items/${piece.item_id}`;
  const actions = add(row,"div",undefined,"checkout-actions");
  add(row,"p",piece.piece_no);
  const show = add(actions,"button",t("Show card code"),"btn btn-outline");
  show.type = "button";
  const output = add(row,"p");
  output.hidden = true;
  show.onclick = async () => {
    if (!output.hidden) {
      output.textContent = "";
      output.hidden = true;
      show.textContent = t("Show card code");
      return;
    }
    show.disabled = true;
    status.textContent = "";
    try {
      const result = await request<{random_code:string}>(path + "/card");
      output.textContent = result.random_code;
      output.hidden = false;
      output.tabIndex = -1;
      output.focus();
      show.textContent = t("Hide card code");
    } catch (error) {status.textContent = message(error);}
    finally {show.disabled = false;}
  };
  if (piece.can_add_holding) {
    const claim = add(actions,"button",t("Add to My pieces"),"btn btn-outline");
    claim.type = "button";
    claim.onclick = async () => {
      claim.disabled = true;
      try {
        await request(path + "/holding",{method:"POST",body:{}});
        claim.remove();
        status.textContent = t("Added to My pieces.");
      } catch (error) {status.textContent = message(error);}
      finally {claim.disabled = false;}
    };
  }
}

function renderDetail(root:HTMLElement, order:Order, status:HTMLElement, title:HTMLElement) {
  root.replaceChildren();
  title.textContent = order.order_no;
  title.focus();
  link(root,t("Back to orders"),location.pathname);
  const summary = add(root,"section",undefined,"home-card");
  add(summary,"h2",t("Order summary"),"t-h3");
  facts(summary,order);
  if (order.cancellation_pending) add(summary,"p",order.cancellation_review ? t("Cancellation under review.") : t("Cancellation requested."));
  const next = paymentLink(order);
  if (next && order.payment_due_at) {
    add(summary,"p",t("Pay by {0}", date(order.payment_due_at)));
    link(summary,order.payment_host ? t("Continue to Shopify payment") : t("Open payment preview"),next.href);
  }
  if (order.items.length) {
    const pieces = add(root,"section",undefined,"home-card");
    add(pieces,"h2",t("Pieces"),"t-h3");
    const list = add(pieces,"ul",undefined,"checkout-lines");
    for (const piece of order.items) {
      const slot = add(list,"li",undefined,"order-piece-row");
      const row = add(slot,"div");
      add(row,"h3",piece.title,"t-h3");
      const lines = [piece.variant_title,piece.recipient ? t("For {0}", piece.recipient) : null];
      const amount = piece.paid_minor ?? piece.unit_price_minor;
      if (amount !== null) lines.push(money(amount,order.totals.currency));
      const description = lines.filter(Boolean).join(" · ");
      if (description) add(row,"p",description);
      if (piece.photo_ids?.length) {
        const photos = add(slot,"ul",undefined,"order-photos");
        for (const [index,id] of piece.photo_ids.entries()) {
          link(add(photos,"li"),t("Piece photo {0}", index + 1),`/apps/orfate/v1/orders/${order.order_no}/photos/${id}`);
        }
      }
      renderCard(row,order,piece,status);
      const aftersales = title.closest<HTMLElement>("[data-orders]")?.dataset.aftersalesUrl;
      if (aftersales) {
        if (piece.aftersale_no) link(row,t("View service request"),aftersales + "?case=" + encodeURIComponent(piece.aftersale_no));
        else if (piece.can_request_aftersale && piece.item_id) {
          link(row,t("Request service"),aftersales + href(order.order_no) + "&item=" + piece.item_id);
        }
      }
    }
    if (order.no_price_slip) add(pieces,"p",t("This package ships without a price slip."));
  }
  const timeline = Object.entries(order.status_times).sort((a,b) => Date.parse(a[1]) - Date.parse(b[1]));
  if (timeline.length) {
    const section = add(root,"section",undefined,"home-card");
    add(section,"h2",t("Order history"),"t-h3");
    const list = add(section,"ol",undefined,"checkout-lines");
    for (const [value,at] of timeline) add(list,"li",`${state(value)} · ${date(at)}`);
  }
  if (order.shipments.length) {
    const section = add(root,"section",undefined,"home-card");
    add(section,"h2",t("Shipments"),"t-h3");
    for (const shipment of order.shipments) {
      add(section,"p",[shipment.carrier,shipment.tracking_no,date(shipment.shipped_at)].filter(Boolean).join(" · "));
      if (shipment.delivered_at) {
        const label = shipment.delivery_confirmation_method === "fallback" ? t("Assumed delivered") : t("Delivered");
        add(section,"p",`${label} ${date(shipment.delivered_at)}`);
      }
    }
  }
  if (order.related_orders.length) {
    const section = add(root,"section",undefined,"home-card");
    add(section,"h2",t("Related orders"),"t-h3");
    for (const related of order.related_orders) link(section,related.order_no,href(related.order_no));
  }
  renderHolding(root,order,status);
  renderCancellation(root,order,status,next => renderDetail(root,next,status,title));
}

async function loadOrders(root:HTMLElement) {
  const title = root.querySelector<HTMLElement>("[data-orders-heading]")!;
  const status = root.querySelector<HTMLElement>("[data-order-status]")!;
  const content = root.querySelector<HTMLElement>("[data-order-content]")!;
  const query = new URLSearchParams(location.search);
  const reference = query.get("order");
  try {
    if (reference) {
      if (!orderNo.test(reference)) throw new StorefrontError("not_found",404);
      const result = await request<Order>(`/orders/${reference}`);
      renderDetail(content,result,status,title);
    } else {
      const current = Math.max(1,Number.parseInt(query.get("page") ?? "",10) || 1);
      const result = await request<{orders:Summary[];next_page:number | null}>(`/orders?page=${current}`);
      if (!result.orders.length) add(content,"p",t("You don’t have any orders yet."));
      const list = result.orders.length ? add(content,"div",undefined,"order-list") : content;
      for (const order of result.orders) {
        const item = add(list,"article",undefined,"order-list-item");
        const heading = add(item,"h2",undefined,"t-h3");
        link(heading,order.order_no,href(order.order_no));
        add(item,"p",`${state(order.status)} · ${date(order.created_at)}`,"order-meta");
        add(item,"p",money(order.totals.total_minor,order.totals.currency),"order-total");
      }
      const pages = add(content,"nav",undefined,"checkout-actions");
      pages.setAttribute("aria-label",t("Order pages"));
      if (current > 1) link(pages,t("Previous page"),`?page=${current - 1}`);
      if (result.next_page) link(pages,t("Next page"),`?page=${result.next_page}`);
      if (!pages.childElementCount) pages.remove();
    }
    status.textContent = "";
  } catch (error) {status.textContent = message(error);}
}

export function initOrders() {
  const lookup = document.querySelector<HTMLFormElement>("[data-order-lookup]");
  if (lookup) setupLookup(lookup);
  const orders = document.querySelector<HTMLElement>("[data-orders]");
  if (orders) void loadOrders(orders);
}
