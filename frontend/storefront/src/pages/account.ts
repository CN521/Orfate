import {storePath, t} from "../language";
import { newRequestKey, request, StorefrontError } from "../api";

type Field = "display_name" | "handle";
type Profile = {
  display_name: string | null;
  handle: string | null;
  complete: boolean;
  remaining_changes: Record<Field, number>;
};

export function initAccount() {
  const root = document.querySelector<HTMLElement>("[data-account-details]");
  if (!root) return;
  const form = root.querySelector<HTMLFormElement>("[data-account-form]")!;
  const dialog = root.querySelector<HTMLDialogElement>("[data-account-onboarding]")!;
  const inline = root.querySelector<HTMLElement>("[data-account-inline]")!;
  const onboarding = dialog.querySelector<HTMLElement>("[data-account-onboarding-fields]")!;
  const status = root.querySelector<HTMLElement>("[data-account-load]")!;
  const retry = root.querySelector<HTMLButtonElement>("[data-account-retry]")!;
  const feedback = form.querySelector<HTMLElement>("[data-account-feedback]")!;
  const saved = root.querySelector<HTMLElement>("[data-account-saved]")!;
  const submit = form.querySelector<HTMLButtonElement>("[type=submit]")!;
  const fields = {
    display_name: form.querySelector<HTMLInputElement>("[name=display_name]")!,
    handle: form.querySelector<HTMLInputElement>("[name=handle]")!,
  };
  const counts = {
    display_name: form.querySelector<HTMLElement>("[data-account-name-changes]")!,
    handle: form.querySelector<HTMLElement>("[data-account-handle-changes]")!,
  };
  const keys = ["display_name", "handle"] as const;
  const returnTo = new URLSearchParams(location.search).get("return_to");
  const accountHome = new URL(root.dataset.accountHome || storePath("/pages/my-home"), location.origin);
  let current: Profile;
  let pending: {payload: string; key: string} | undefined;

  function show(profile: Profile) {
    current = profile;
    for (const field of keys) {
      fields[field].value = profile[field] ?? "";
      counts[field].hidden = !profile.complete;
      counts[field].textContent = t("Changes left this year: {0}", profile.remaining_changes[field]);
    }
    status.hidden = true;
    form.hidden = false;
    if (profile.complete) {
      inline.prepend(form);
      if (dialog.open) {
        dialog.close();
        fields.display_name.focus();
      }
    } else {
      onboarding.append(form);
      if (!dialog.open) dialog.showModal();
    }
  }

  async function load() {
    retry.hidden = true;
    status.hidden = false;
    status.textContent = t("Loading account details…");
    try {
      show(await request<Profile>("/me"));
    } catch (error) {
      status.textContent = error instanceof StorefrontError ? error.message : t("Account details could not be loaded.");
      retry.hidden = false;
    }
  }

  dialog.addEventListener("cancel", event => event.preventDefault());
  retry.addEventListener("click", () => void load());
  form.addEventListener("input", event => {
    if (event.target instanceof HTMLInputElement) event.target.removeAttribute("aria-invalid");
    feedback.textContent = "";
    saved.textContent = "";
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled || !current) return;
    feedback.textContent = "";
    saved.textContent = "";
    keys.forEach(field => fields[field].removeAttribute("aria-invalid"));
    const body: Partial<Record<Field, string>> = {};
    for (const field of keys) {
      const value = fields[field].value.trim();
      if (!current.complete || value !== current[field]) body[field] = value;
    }
    if (!Object.keys(body).length) {
      feedback.textContent = t("No changes to save.");
      return;
    }
    const payload = JSON.stringify(body);
    if (pending?.payload !== payload) pending = {payload, key: newRequestKey()};
    submit.disabled = true;
    keys.forEach(field => { fields[field].readOnly = true; });
    try {
      const result = await request<Profile>("/me", {method:"PATCH", body, idempotencyKey:pending.key});
      show(result);
      if (result.complete && accountHome.origin === location.origin && returnTo === accountHome.pathname) {
        location.assign(accountHome.pathname);
      }
      pending = undefined;
      saved.textContent = t("Account details saved.");
    } catch (error) {
      if (error instanceof StorefrontError) {
        feedback.textContent = error.message;
        const invalid = error.details.fields;
        const field = keys.find(name => name === error.details.field || (Array.isArray(invalid) && invalid.includes(name)));
        if (field) {
          fields[field].setAttribute("aria-invalid", "true");
          fields[field].focus();
        }
      } else {
        feedback.textContent = t("Account details could not be saved.");
      }
    } finally {
      submit.disabled = false;
      keys.forEach(field => { fields[field].readOnly = false; });
    }
  });
  void load();
}
