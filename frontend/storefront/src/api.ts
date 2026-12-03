import {t} from "./language.ts";
const PROXY = "/apps/orfate/v1";
const signedKeys = new Set(["logged_in_customer_id", "customer_id", "shop", "signature", "timestamp", "path_prefix"]);
const messages: Record<string, string> = {
  login_required: "Sign in to continue.",
  email_preferences_link_invalid: "This email preference link is invalid or has expired.",
  profile_incomplete: "Complete your account details to continue.",
  handle_taken: "This custom ID is already in use.",
  name_change_limit: "You’ve used all three changes for this field this year.",
  time_unknown: "The reading needs at least the hour of birth.",
  place_unresolved: "Choose a birthplace from the list.",
  longitude_span_too_wide: "Choose a district to narrow down the birthplace.",
  duplicate_profile: "A matching profile already exists.",
  recalc_limit_reached: "This profile has used its three recalculations for the month.",
  profile_limit_reached: "Your account has reached its ten-profile limit.",
  address_limit_reached: "This profile already has five addresses.",
  cart_token_invalid: "Your guest bag session ended. You can start a new bag.",
  cart_empty: "Your shopping bag is empty.",
  checkout_line_limit: "Reduce the number of pieces in this order and try again.",
  out_of_stock: "Some pieces are no longer available in the requested quantity.",
  recipient_unavailable: "Update the recipient in your shopping bag before continuing.",
  recipients_not_confirmed: "Confirm the recipient and shipping address before continuing.",
  quote_changed: "Your bag or price changed. Review a new quote before continuing.",
  quote_expired: "This quote expired. Return to delivery to review a new quote.",
  payment_link_expired: "The payment window for this order has ended.",
  order_lookup_failed: "We couldn’t find an order with those details.",
  order_not_cancellable: "This order can’t be cancelled online.",
  aftersale_unavailable: "This piece isn’t eligible for an online request.",
  aftersale_window_closed: "The request window for this piece has ended.",
  aftersale_duplicate: "A request already covers this piece.",
  aftersale_photo_required: "Attach a photo of the shipping issue.",
  aftersale_evidence_invalid: "Check the format and size of the attachments.",
  group_name_taken: "Use a different group name.",
  profile_linked: "This linked profile cannot be recalculated.",
  profile_replace_confirmation_required: "Confirm that you want to replace your existing reading.",
  validation_failed: "Check the highlighted information and try again.",
  forbidden: "This action isn’t available for your account.",
  not_found: "We couldn’t find that information.",
  verify_failed: "We couldn’t verify the piece. Check the engraved number and the card code.",
  already_held: "This piece already has a registered owner. We let them know about your request.",
  rate_limited: "Please wait a moment before trying again.",
  service_paused: "This feature is temporarily unavailable.",
  idempotency_conflict: "This request has already been used. Review the details and try again.",
  network_error: "Your connection was interrupted. Check your connection and try again.",
  internal_error: "Something went wrong. Please try again in a moment.",
};

export class StorefrontError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: Record<string, unknown>;

  constructor(code: string, status: number, details: Record<string, unknown> = {}) {
    super(t(messages[code] ?? messages.internal_error!));
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export function proxyUrl(path: string) {
  const [pathname, query = ""] = path.split("?", 2);
  if (!pathname || !/^\/[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_.%~-]+)*$/.test(pathname) ||
      /(?:^|\/)\.{1,2}(?:\/|$)|%2e|%2f|%5c|%3f|%23|%25/i.test(pathname) || path.includes("#")) {
    throw new TypeError("Invalid Orfate endpoint");
  }
  if ([...new URLSearchParams(query).keys()].some(key => signedKeys.has(key.toLowerCase()))) {
    throw new TypeError("Identity comes from Shopify");
  }
  return PROXY + path;
}

export function loginReturnUrl(configured: string, current: URL) {
  const login = new URL(configured || "/account/login", current.origin);
  if (login.origin !== current.origin || login.username || login.password) return null;
  login.hash = "";
  login.searchParams.set("return_to", current.pathname + current.search);
  return login.href;
}

type APIOptions = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  idempotencyKey?: string;
  redirectOnLogin?: boolean;
  guestCode?: string;
  cartToken?: string;
};

export const newRequestKey = () => crypto.randomUUID();

export async function request<T>(path: string, options: APIOptions = {}): Promise<T> {
  const {method = "GET", body, signal, idempotencyKey, redirectOnLogin = true, guestCode, cartToken} = options;
  const url = proxyUrl(path);
  const headers = new Headers({Accept: "application/json"});
  if (method === "GET" && typeof document !== "undefined" && document.body?.hasAttribute("data-orfate-ngrok-preview")) {
    headers.set("ngrok-skip-browser-warning", "1");
  }
  if (guestCode) headers.set("X-Orfate-Guest-Code", guestCode);
  if (cartToken) headers.set("X-Orfate-Cart-Token", cartToken);
  if (method !== "GET") headers.set("Idempotency-Key", idempotencyKey ?? newRequestKey());
  if (body !== undefined) {
    if (method === "GET") throw new TypeError("GET cannot contain a body");
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(url, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      signal, credentials: "same-origin", redirect: "error", cache: "no-store",
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new StorefrontError("network_error", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (response.ok && data !== null) return data as T;
  const code = response.status >= 500
    ? response.status === 503 && data?.error?.code === "service_paused" ? "service_paused" : "internal_error"
    : typeof data?.error?.code === "string" ? data.error.code
      : response.status === 401 ? "login_required" : response.status === 429 ? "rate_limited" : "internal_error";
  if (code === "login_required" && redirectOnLogin && typeof window !== "undefined") {
    const target = loginReturnUrl(document.body.dataset.loginUrl ?? "", new URL(window.location.href));
    if (target) window.location.assign(target);
  }
  const details = data?.error?.details;
  throw new StorefrontError(code, response.status, details && typeof details === "object" && !Array.isArray(details) ? details : {});
}
