import {newRequestKey, request, StorefrontError} from "../api";

export type Recipient = {id:string;name:string;self:boolean;group:string | null};
export type SavedItem = {
  id:string; product_code:string; title:string; handle:string | null; image:string | null;
  profile_id:string | null; recipient_unavailable:boolean;
};
export type BagItem = SavedItem & {
  quantity:number; variant_title:string | null; currency:string; price_minor:number; available:boolean;
};
export type Favorites = {items:SavedItem[]; recipients:Recipient[]};
export type Bag = {authenticated:boolean;count:number;items:BagItem[];recipients:Recipient[];
  totals:{currency:string;amount_minor:number}[]};

const tokenKey = "orfate.guest-bag.v1";
let memoryToken: string | undefined;
let queue: Promise<unknown> = Promise.resolve();
const pending = new Map<string,string>();

export const orfateBagEnabled = () => document.body.hasAttribute("data-orfate-bag");

export function bagToken() {
  try {
    const persistent = localStorage.getItem(tokenKey);
    if (persistent) return persistent;
  } catch { /* Try same-tab storage next. */ }
  try {return sessionStorage.getItem(tokenKey) ?? memoryToken;}
  catch {return memoryToken;}
}

function storeToken(token: string | undefined) {
  let persisted = false;
  try {
    if (token) {
      localStorage.setItem(tokenKey,token);
      persisted = true;
    }
    else localStorage.removeItem(tokenKey);
  } catch { /* Same-tab storage can still keep the guest bag. */ }
  try {
    if (token && !persisted) {
      sessionStorage.setItem(tokenKey,token);
      persisted = true;
    } else sessionStorage.removeItem(tokenKey);
  } catch { /* The current page can still use the token from memory. */ }
  memoryToken = persisted ? undefined : token;
}

function clearIfCurrent(token: string | undefined) {
  if (token && bagToken() === token) storeToken(undefined);
}

async function guestSession() {
  const cached = bagToken();
  if (cached) return cached;
  const issue = async () => {
    const previous = bagToken();
    if (previous) return previous;
    const {token} = await request<{token:string | null}>("/cart/session", {method:"POST",redirectOnLogin:false});
    const current = bagToken() ?? token ?? undefined;
    if (current) storeToken(current);
    return current;
  };
  return navigator.locks ? navigator.locks.request(tokenKey, issue) : issue();
}

export async function readBag() {
  const token = bagToken();
  try {
    const result = await request<Bag>("/cart", {cartToken:token,redirectOnLogin:false});
    if (result.authenticated) clearIfCurrent(token);
    return result;
  } catch (error) {
    if (!(error instanceof StorefrontError) || error.code !== "cart_token_invalid" || !token) throw error;
    clearIfCurrent(token);
    return request<Bag>("/cart", {redirectOnLogin:false});
  }
}

export function mutateBag(method: "POST" | "PATCH" | "DELETE", body: unknown) {
  const work = queue.then(async () => {
    const token = method === "POST" ? await guestSession() : bagToken();
    const fingerprint = JSON.stringify([method,body,token]);
    const key = pending.get(fingerprint) ?? newRequestKey();
    pending.set(fingerprint,key);
    try {
      const bag = await request<Bag>("/cart", {method,body,cartToken:token,idempotencyKey:key,redirectOnLogin:false});
      pending.delete(fingerprint);
      if (bag.authenticated) clearIfCurrent(token);
      window.dispatchEvent(new CustomEvent("orfate:bag-change",{detail:bag}));
      return bag;
    } catch (error) {
      if (error instanceof StorefrontError && error.status > 0 && error.status < 500) {
        pending.delete(fingerprint);
        if (error.code === "cart_token_invalid") clearIfCurrent(token);
      }
      throw error;
    }
  });
  queue = work.catch(() => {});
  return work;
}

export function openBag(trigger?: HTMLElement) {
  window.dispatchEvent(new CustomEvent("orfate:open-bag",{detail:trigger}));
}
