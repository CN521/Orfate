import {pageLocale, storePath, t} from "../language";
import {newRequestKey, proxyUrl, request, StorefrontError} from "../api";
import {money} from "./catalog-context";
import {add, link, message} from "./home-controls";

const types = {
  return: t("Return"), exchange: t("Exchange"), repair: t("Repair"),
  shipping_issue: t("Shipping issue"), custom: t("Custom order service"),
};
const states: Record<string, string> = {
  submitted: t("Request received"), approved: t("Approved"), rejected: t("Declined"),
  awaiting_return: t("Return shipment ready"), received: t("Return received"),
  inspected: t("Inspection complete"), disposed: t("Item processed"),
  replacement_pending: t("Preparing replacement"), refund_pending: t("Refund in progress"), refund_review: t("Refund under review"), complete: t("Closed"),
};
type Case = {
  aftersale_no: string; type: keyof typeof types; status: string; order_no: string; title: string;
  piece_no: string | null; refund_minor: number; currency: string; reason: string;
  return_carrier: string | null; return_tracking: string | null; outbound_carrier: string | null;
  outbound_tracking: string | null; replacement_order_no: string | null; decision_note?: string;
  events: {status: string; at: string}[];
  evidence: {mime: string; ticket: string}[];
};
const mib = 1024 * 1024;
const state = (key: string) => states[key] ?? t("Processing");
const time = new Intl.DateTimeFormat(pageLocale(), {dateStyle: "medium", timeStyle: "short"});

function details(root: HTMLElement, item: Case) {
  root.replaceChildren();
  link(root, t("All requests"), location.pathname);
  const section = add(root, "section", undefined, "home-card");
  const heading = add(section, "h2", item.aftersale_no, "t-h3");
  heading.tabIndex = -1;
  add(section, "p", [types[item.type], item.title, item.piece_no].filter(Boolean).join(" · "));
  link(section, item.order_no, storePath("/pages/orders?order=") + encodeURIComponent(item.order_no));
  add(section, "p", item.reason);
  if (item.decision_note) add(section, "p", item.decision_note);
  if (item.return_tracking) {
    add(section, "h3", t("Return shipment"), "t-h3");
    add(section, "p", [item.return_carrier, item.return_tracking].filter(Boolean).join(" · "));
    if (item.return_carrier === "Local return") add(section, "p", t("This return label is for the local preview."));
  }
  if (item.outbound_tracking) {
    add(section, "h3", t("Shipment to you"), "t-h3");
    add(section, "p", [item.outbound_carrier, item.outbound_tracking].filter(Boolean).join(" · "));
  }
  if (item.replacement_order_no) {
    link(section, t("View replacement order"), storePath("/pages/orders?order=") + encodeURIComponent(item.replacement_order_no));
  }
  if (item.refund_minor) add(section, "p", t("Refunded") + " " + money(item.refund_minor, item.currency));
  if (item.evidence.length) {
    add(section, "h3", t("Attachments"), "t-h3");
    const attachments = add(section, "ul", undefined, "checkout-lines");
    item.evidence.forEach((file, index) => {
      const label = file.mime === "video/mp4" ? t("Video") : t("Photo");
      const anchor = link(add(attachments, "li"), label + " " + (index + 1),
        proxyUrl("/aftersales/evidence?ticket=" + encodeURIComponent(file.ticket)));
      anchor.target = "_blank";
      anchor.rel = "noreferrer";
    });
  }
  add(section, "h3", t("Request updates"), "t-h3");
  const timeline = add(section, "ol", undefined, "checkout-lines");
  item.events.forEach(event => add(timeline, "li", state(event.status) + " · " + time.format(new Date(event.at))));
  heading.focus();
}

function encode(file: File) {
  return new Promise<{mime: string; content: string}>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new StorefrontError("aftersale_evidence_invalid", 422));
    reader.onload = () => {
      const data = String(reader.result);
      resolve({mime: file.type, content: data.slice(data.indexOf(",") + 1)});
    };
    reader.readAsDataURL(file);
  });
}

async function application(root: HTMLElement, status: HTMLElement, orderNo: string, itemId: number) {
  const order = await request<{
    status: string; type: string; aftersale_types?: (keyof typeof types)[];
    items: {item_id: number; title: string; can_request_aftersale?: boolean}[];
  }>("/orders/" + orderNo);
  const item = order.items.find(line => line.item_id === itemId && line.can_request_aftersale);
  if (!item) throw new StorefrontError("aftersale_unavailable", 409);
  link(root, t("Back to order"), storePath("/pages/orders?order=") + orderNo);
  const form = add(root, "form", undefined, "home-card home-stack checkout-form");
  add(form, "h2", item.title, "t-h3");
  const fields = add(form, "fieldset", undefined, "home-stack");
  const kind = add(add(fields, "label", t("Request type")), "select");
  const available: (keyof typeof types)[] = order.aftersale_types ?? (order.status !== "delivered"
    ? ["shipping_issue"] : order.type === "custom"
      ? ["custom", "shipping_issue"] : ["return", "exchange", "repair", "shipping_issue"]);
  for (const type of available) {
    add(kind, "option", types[type]).value = type;
  }
  const reason = add(add(fields, "label", t("Reason")), "textarea");
  reason.required = true;
  reason.minLength = 3;
  reason.maxLength = 1200;
  reason.rows = 4;
  const upload = add(add(fields, "label", t("Photos or video")), "input");
  upload.type = "file";
  upload.multiple = true;
  upload.accept = "image/jpeg,image/png,video/mp4";
  const help = add(fields, "p", t("Up to 4 files (JPG, PNG or MP4). Photos up to 2 MB, videos up to 12 MB and all files up to 16 MB."));
  help.id = "aftersales-file-help";
  const photo = add(fields, "p", t("A photo is required for shipping issues."));
  photo.id = "aftersales-photo-help";
  upload.setAttribute("aria-describedby", help.id + " " + photo.id);
  const submit = add(fields, "button", t("Submit request"), "btn");
  submit.type = "submit";
  let key = newRequestKey();
  fields.oninput = () => {key = newRequestKey();};
  form.onsubmit = async event => {
    event.preventDefault();
    if (fields.disabled) return;
    fields.disabled = true;
    status.textContent = t("Submitting request…");
    try {
      const files = [...(upload.files ?? [])];
      if (files.length > 4 || files.reduce((total, file) => total + file.size, 0) > 16 * mib ||
          files.some(file => !["image/jpeg", "image/png", "video/mp4"].includes(file.type) ||
            file.size > (file.type === "video/mp4" ? 12 : 2) * mib)) {
        throw new StorefrontError("aftersale_evidence_invalid", 422);
      }
      if (kind.value === "shipping_issue" && !files.some(file => file.type.startsWith("image/"))) {
        throw new StorefrontError("aftersale_photo_required", 422);
      }
      const result = await request<Case>("/aftersales", {
        method: "POST", idempotencyKey: key, body: {
          order_no: orderNo, item_id: itemId, type: kind.value, reason: reason.value.trim(),
          evidence: await Promise.all(files.map(encode)),
        },
      });
      history.replaceState(null, "", "?case=" + encodeURIComponent(result.aftersale_no));
      details(root, result);
      status.textContent = t("Request submitted.");
    } catch (error) {status.textContent = message(error);}
    finally {fields.disabled = false;}
  };
}

export async function initAfterSales() {
  const root = document.querySelector<HTMLElement>("[data-aftersales-content]");
  const status = document.querySelector<HTMLElement>("[data-aftersales-status]");
  if (!root || !status) return;
  const params = new URLSearchParams(location.search);
  try {
    const reference = params.get("case");
    const order = params.get("order");
    const item = Number(params.get("item"));
    if (reference) {
      if (!/^AS-[A-F0-9]{32}$/.test(reference)) throw new StorefrontError("not_found", 404);
      details(root, await request<Case>("/aftersales/" + reference));
    } else if (order) {
      if (!/^OF-[A-F0-9]{32}$/.test(order) || !Number.isSafeInteger(item) || item < 1) {
        throw new StorefrontError("not_found", 404);
      }
      await application(root, status, order, item);
    } else {
      link(root, t("View orders"), storePath("/pages/orders"));
      const before = params.get("before");
      const result = await request<{items: Case[]; before: number | null}>(
        "/aftersales" + (before && /^[0-9]+$/.test(before) ? "?before=" + before : ""));
      if (!result.items.length) add(root, "p", t("You don’t have any requests yet. Open an order to start one."));
      for (const entry of result.items) {
        const card = add(root, "article", undefined, "home-card");
        link(add(card, "h2", undefined, "t-h3"), types[entry.type] + " · " + entry.title,
          "?case=" + encodeURIComponent(entry.aftersale_no));
        add(card, "p", state(entry.status) + " · " + entry.order_no);
      }
      if (result.before) link(root, t("Older requests"), "?before=" + result.before);
      if (before) link(root, t("Latest requests"), location.pathname);
    }
    status.textContent = "";
  } catch (error) {status.textContent = message(error);}
}
