import {pageLocale, t} from "../language";
import {newRequestKey, request, StorefrontError} from "../api";

export function add<K extends keyof HTMLElementTagNameMap>(parent: HTMLElement, tag: K, text?: string, className?: string) {
  const item = document.createElement(tag);
  if (text) item.textContent = text;
  if (className) item.className = className;
  parent.append(item);
  return item;
}

export function button(parent: HTMLElement, text: string, handler: () => void) {
  const control = add(parent, "button", text, "btn btn-outline");
  control.type = "button";
  control.onclick = handler;
  return control;
}

export function link(parent: HTMLElement, text: string, url: string, className = "text-link") {
  const anchor = add(parent, "a", text, className);
  anchor.href = url;
  return anchor;
}

export const message = (error: unknown) => error instanceof StorefrontError ? error.message : t("Something went wrong. Try again.");
export const formValues = (form: HTMLFormElement) => Object.fromEntries(new FormData(form).entries());
export const localDate = (date: string) => new Intl.DateTimeFormat(pageLocale(), {dateStyle:"medium"}).format(new Date(date));

export type Mutate = <T>(method: "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown) => Promise<T>;
export type Confirm = (text: string) => Promise<boolean>;

export function mutations(): Mutate {
  const pending = new Map<string, string>();
  return async <T>(method: "POST" | "PATCH" | "PUT" | "DELETE", path: string, body?: unknown) => {
    const fingerprint = JSON.stringify([method, path, body]);
    const key = pending.get(fingerprint) ?? newRequestKey();
    pending.set(fingerprint, key);
    try {
      const result = await request<T>(path, {method, body, idempotencyKey:key});
      pending.delete(fingerprint);
      return result;
    } catch (error) {
      if (error instanceof StorefrontError && error.status > 0 && error.status < 500) pending.delete(fingerprint);
      throw error;
    }
  };
}

export async function busy(control: HTMLButtonElement | HTMLInputElement, status: HTMLElement, operation: () => Promise<void>) {
  if (control.disabled) return;
  control.disabled = true;
  status.textContent = "";
  try {await operation();}
  catch (error) {status.textContent = message(error);}
  finally {control.disabled = false;}
}

export function confirmation(dialog: HTMLDialogElement): Confirm {
  return text => new Promise(resolve => {
    dialog.querySelector<HTMLElement>("[data-confirm-message]")!.textContent = text;
    dialog.returnValue = "cancel";
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), {once:true});
    dialog.showModal();
  });
}
